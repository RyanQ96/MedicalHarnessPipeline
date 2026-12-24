"""Finite, two-lane, synchronous request boundary. No network, model loader or GPU code."""

from collections import Counter, deque
from dataclasses import dataclass
from hashlib import sha256
import json
import threading
import time
import uuid

Q = "Qwen/Qwen3.5-35B-A3B"
G = "openai/gpt-oss-20b"
MODELS = (Q, G)
NS = 10**9


class Halt(RuntimeError):
    pass


def need(condition, why):
    if not condition:
        raise Halt(why)


def raw(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def sha(data):
    return sha256(data).hexdigest()


@dataclass(frozen=True)
class Limits:
    questions: int = 3
    reports: int = 3
    qwen: int = 2
    gpt: int = 2
    ready: int = 2
    timeout: int = 30
    request_bytes: int = 131072
    response_bytes: int = 131072
    attempts: int = 200

    def __post_init__(self):
        for v, cap in [
            (self.questions, 8),
            (self.reports, 8),
            (self.qwen, 8),
            (self.gpt, 8),
            (self.ready, 32),
            (self.timeout, 300),
            (self.request_bytes, 1 << 20),
            (self.response_bytes, 1 << 20),
            (self.attempts, 200),
        ]:
            need(type(v) is int and 0 < v <= cap, "limits")

    @property
    def callers(self):
        return self.questions * self.reports


@dataclass(frozen=True)
class Ticket:
    batch: str
    no: int
    slot: int
    node: str
    model: str
    request: str
    size: int

    @property
    def uid(self):
        return f"{self.batch}-{self.no}"


@dataclass(frozen=True)
class Receipt:
    uid: str
    model: str
    request: str
    body: bytes
    finish: str = "stop"


@dataclass
class Job:
    ticket: Ticket
    body: bytes
    state: str = "park"
    result: bytes | None = None


class Fair:
    """Bounded synchronous producers: one per branch, not one future per possible call."""

    def __init__(self, n):
        self.n = n
        self.turn = 0
        self.box = {}
        self.size = 0

    def add(self, slot, job):
        self.box.setdefault(slot, deque()).append(job)
        self.size += 1

    def take(self):
        need(self.size, "underflow")
        for k in range(self.n):
            slot = (self.turn + k) % self.n
            if slot in self.box:
                queue = self.box[slot]
                job = queue.popleft()
                self.turn = (slot + 1) % self.n
                if not queue:
                    del self.box[slot]
                self.size -= 1
                return job
        raise Halt("round_robin")


class Broker:
    """One condition linearizes accounting/dispatch/refusal. Never call services under it."""

    def __init__(self, graphs, services, limits, origin_ns=None):
        self.l = limits
        self.n = len(graphs)
        need(1 <= self.n <= 116 and set(services) == set(MODELS), "manifest")
        self.origin = origin_ns or time.monotonic_ns()
        self.until = self.origin + limits.timeout * NS
        self.batch = uuid.uuid4().hex
        self.services = dict(services)
        self.cv = threading.Condition()
        self.graphs = []
        for graph in graphs:
            need(0 < len(graph) <= limits.attempts, "graph_budget")
            clone = {}
            for node, (model, deps) in graph.items():
                need(
                    model in MODELS and set(deps) <= clone.keys() and len(set(deps)) == len(deps),
                    "dag",
                )
                clone[node] = (model, tuple(deps))
            self.graphs.append(clone)
        self.cap = {Q: limits.qwen, G: limits.gpt}
        self.parked = {k: Fair(self.n) for k in MODELS}
        self.ready = {k: deque() for k in MODELS}
        self.active = Counter()
        self.peak = Counter()
        self.peak_ready = Counter()
        self.count = Counter()
        self.done = [set() for _ in graphs]
        self.seen = set()
        self.jobs = {}
        self.first = None
        self.log = []
        self.threads = []
        self.closed = False
        self.unknown = set()
        self.open_slots = set()
        self.sealed = False
        self.completed = set()
        self.declined = set()
        self.event(
            "batch",
            batch=self.batch,
            n=self.n,
            limits=vars(limits).copy(),
            graph=sha(raw(self.graphs)),
        )

    def event(self, kind, t=None, **detail):
        self.log.append(
            dict(
                seq=len(self.log),
                at_ns=time.monotonic_ns() - self.origin,
                kind=kind,
                ticket=t.uid if t else None,
                **detail,
            )
        )

    def abort(self, why, t=None):
        with self.cv:
            if self.sealed:
                return
            if self.first is None:
                self.first = why
                self.event("stop", t, reason=why)
                for j in self.jobs.values():
                    if j.state in ("park", "ready"):
                        j.state = "cancel"
                        j.body = b""
                        self.event("cancel", j.ticket)
                    elif j.state == "dispatch":
                        self.unknown.add(j.ticket.uid)
                self.cv.notify_all()

    def check(self):
        if time.monotonic_ns() >= self.until:
            self.abort("deadline")
        need(not self.first and not self.closed, self.first or "closed")

    def wait(self):
        self.check()
        self.cv.wait(timeout=max(0, (self.until - time.monotonic_ns()) / NS))
        self.check()

    def register(self, slot):
        with self.cv:
            self.check()
            need(
                0 <= slot < self.n
                and slot not in self.completed
                and slot not in self.open_slots
                and len(self.open_slots) < self.l.questions,
                "window",
            )
            self.open_slots.add(slot)
            self.event("start", slot=slot)

    def export(self, slot, signature, state_hash=None):
        with self.cv:
            self.check()
            need(
                slot in self.open_slots
                and self.done[slot] == set(self.graphs[slot])
                and not any(j.ticket.slot == slot for j in self.jobs.values()),
                "unjoined_export",
            )
            self.open_slots.remove(slot)
            self.completed.add(slot)
            self.event("export", slot=slot, signature=signature, state_hash=state_hash)

    def fill(self, model):
        waiting = self.parked[model]
        ready = self.ready[model]
        while not self.first and waiting.size and len(ready) < self.l.ready:
            j = waiting.take()
            j.state = "ready"
            ready.append(j)
            self.event("ready", j.ticket)
        self.peak_ready[model] = max(self.peak_ready[model], len(ready))

    def call(self, slot, node, model, body):
        try:
            with self.cv:
                self.check()
                need(slot in self.open_slots and node in self.graphs[slot], "request_scope")
                route, deps = self.graphs[slot][node]
                need(
                    route == model
                    and (slot, node) not in self.seen
                    and set(deps) <= self.done[slot],
                    "order_or_replay",
                )
                need(
                    type(body) is bytes
                    and 0 < len(body) <= self.l.request_bytes
                    and json.loads(body)["model"] == model,
                    "payload",
                )
                need(
                    self.count[slot] < self.l.attempts and len(self.jobs) < self.l.callers,
                    "producer_budget",
                )
                t = Ticket(self.batch, len(self.seen) + 1, slot, node, model, sha(body), len(body))
                self.seen.add((slot, node))
                self.count[slot] += 1
                j = Job(t, body)
                self.jobs[t.uid] = j
                self.parked[model].add(slot, j)
                self.event(
                    "park",
                    t,
                    slot=slot,
                    node=node,
                    model=model,
                    request=t.request,
                    size=t.size,
                    needs=deps,
                )
                self.fill(model)
                self.cv.notify_all()
                while j.state != "finish":
                    self.wait()
                self.check()
                del self.jobs[t.uid]
                return j.result
        except BaseException as exc:
            self.abort(str(exc) if type(exc) is Halt else "caller_error")
            raise

    def worker(self, model):
        while True:
            with self.cv:
                while not self.first and not self.closed and not self.ready[model]:
                    try:
                        self.wait()
                    except Halt:
                        return
                if self.first or self.closed:
                    return
                try:
                    self.check()
                except Halt:
                    return
                j = self.ready[model].popleft()
                t = j.ticket
                j.state = "dispatch"
                self.active[model] += 1
                self.peak[model] = max(self.peak[model], self.active[model])
                self.event("dispatch", t)
                self.fill(model)
            try:
                r = self.services[model](t, j.body, self.until)
                need(
                    type(r) is Receipt
                    and (r.uid, r.model, r.request) == (t.uid, t.model, t.request),
                    "receipt_binding",
                )
                need(
                    type(r.body) is bytes
                    and 0 < len(r.body) <= self.l.response_bytes
                    and r.finish == "stop",
                    "receipt_shape",
                )
                value = sha(r.body)
            except BaseException as exc:
                with self.cv:
                    if self.sealed:
                        return
                    self.active[model] -= 1
                    j.body = b""
                    j.state = "unknown"
                    self.unknown.add(t.uid)
                    self.abort(str(exc) if type(exc) is Halt else "transport_unknown", t)
                    self.event("unknown", t)
                return
            with self.cv:
                if self.sealed:
                    return
                self.active[model] -= 1
                j.body = b""
                if time.monotonic_ns() >= self.until:
                    self.abort("deadline", t)
                if self.first:
                    self.unknown.discard(t.uid)
                    j.state = "late"
                    self.event("late", t, response=value, size=len(r.body))
                    return
                self.done[t.slot].add(t.node)
                j.state = "finish"
                j.result = r.body
                self.event("finish", t, response=value, size=len(r.body))
                self.cv.notify_all()

    def __enter__(self):
        with self.cv:
            need(not self.threads and not self.closed, "once")
            for model in MODELS:
                for _ in range(self.cap[model]):
                    t = threading.Thread(target=self.worker, args=(model,), daemon=True)
                    t.start()
                    self.threads.append(t)
        return self

    def __exit__(self, ty, exc, tb):
        with self.cv:
            if exc:
                self.abort("batch_exception")
            if not self.first and (
                self.jobs
                or self.open_slots
                or any(self.done[i] != set(g) for i, g in enumerate(self.graphs))
            ):
                self.abort("incomplete")
            self.closed = True
            self.cv.notify_all()
        for t in self.threads:
            t.join(max(0, (self.until - time.monotonic_ns()) / NS))
        with self.cv:
            if any(t.is_alive() for t in self.threads):
                self.abort("undrained")
            if not self.first and time.monotonic_ns() >= self.until:
                self.abort("deadline")
            for j in self.jobs.values():
                if j.state == "dispatch":
                    self.unknown.add(j.ticket.uid)
                    j.state = "unknown"
                    self.event("unknown", j.ticket)
            self.event(
                "sealed",
                first=self.first,
                unknown=sorted(self.unknown),
                exports=sorted(self.completed),
            )
            self.sealed = True
        if not exc and self.first:
            raise Halt(self.first)
