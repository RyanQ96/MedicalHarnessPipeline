"""Opt-in CMP25 B0.2 execution inside the owner's guarded process.

No service lifecycle, authority or standalone launch. The caller supplies the
same per-dispatch guard and request exclusion check as the serial owner.
All output is private working material until independently accepted.
"""
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from copy import copy, deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from threading import Condition, Event, Lock
import time

from medharness import cli, export, full_writer, study_binding
from medharness._writer_contract import CAP, GPT, QWEN, line, require
from medharness.llm import LLM
from medharness.pipeline import Harness
from scripts import full_writer_meter as meter


BASE = "105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d"
RESOLVED = "853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f"
STEPS = ("write", "complete", "local", "whole")


def b02_config():
    """Reconstruct quality.expected from source only, with the frozen science settings."""
    cfg = cli.load_config(Path(__file__).resolve().parents[1] / "configs/w15_recheck.toml")
    cfg["scope_synthesis"].update(complementary=True, guard_challenged_fills=True)
    cfg["full_writer"] = dict(enabled=True, order="uses_first", revision="preserve_explicit",
                              outcome_map="off", relation_completion=True)
    cfg["name"] = "A100-24554-fresh-S021-P1"
    cfg["run"]["workers"] = 1
    for key in ("llm", "verifier"):
        port = meter._PORTS[cfg[key]["model"]]
        cfg[key].update(base_url=f"http://127.0.0.1:{port}", timeout=900, seed=25)
    require(sha256(line(cfg).encode()).hexdigest() == RESOLVED, "B0.2 configuration drift")
    return cfg


class StudyMaps:
    """One question only. A report read always leads to a map, even with zero accepted claims."""

    def __init__(self, pool, llm):
        self.pool, self.llm = pool, llm
        self.lock = Lock()
        self.pending = {}

    def submit(self, lines):
        key = lines[0]["key"]
        snapshot = deepcopy(lines)
        with self.lock:
            require(key not in self.pending, "duplicate study map")
            self.pending[key] = snapshot, self.pool.submit(study_binding.map_report, self.llm, snapshot)

    def take(self, lines):
        key = lines[0]["key"]
        with self.lock:
            snapshot, job = self.pending.pop(key)
        require(snapshot == lines, "study map inputs changed")
        result = job.result()
        require(result["key"] == key and result["sources"] == [s["id"] for s in lines],
                "study map binding changed")
        return result


class Admission:
    """FIFO per model across both outbound clients. No slot held across dependent calls."""

    def __init__(self, origin, journal, guard, permit, limits):
        self.origin, self.journal = origin, journal
        self.guard, self.permit = guard, permit
        self.cv = Condition()
        self.free = limits.copy()
        self.queues = {model: deque() for model in limits}
        self.stopped = Event()

    def now(self):
        return time.monotonic_ns() - self.origin

    def check(self):
        require(not self.stopped.is_set(), "batch stopped")
        self.guard()
        require(not self.stopped.is_set(), "batch stopped")

    def stop(self):
        self.stopped.set()  # Signal even if another caller is inside a slow owner check.
        with self.cv:
            self.cv.notify_all()

    def record(self, event, row):
        self.journal.write(line(dict(event=event, **row)) + "\n")
        self.journal.flush()
        os.fsync(self.journal.fileno())

    @contextmanager
    def request(self, question, raw, step=None):
        queued = self.now()
        row = None
        try:
            body = json.loads(raw)
            model = body["model"]
            with self.cv:
                queue = self.queues[model]
                token = object()
                queue.append(token)
                self.cv.wait_for(lambda: self.stopped.is_set() or (self.free[model] and queue[0] is token))
                guard_start = self.now()
                self.check()
                self.permit(raw)
                require(not self.stopped.is_set(), "batch stopped")
                ticket = question.reserve(step, model, body["max_tokens"])
                start = dict(qid=question.qid, ticket=ticket, model=model, step=step,
                             request=sha256(raw).hexdigest(), queued_ns=queued, guard_ns=guard_start,
                             admitted_ns=self.now(), reserved=body["max_tokens"])
                # A crash after this point leaves a charged start with unknown usage.
                self.record("start", start)
                queue.popleft()
                self.free[model] -= 1
                self.cv.notify_all()
                row = dict(start, status=None, prompt=None, completion=None, finish=None)
                question.calls[ticket] = row
            row["sent_ns"] = self.now()
            yield row
            row["end_ns"] = self.now()
            require(row["status"] == 200 and row["finish"] == "stop"
                    and all(type(row[k]) is int and row[k] > 0 for k in ("prompt", "completion"))
                    and row["completion"] <= row["reserved"], "incomplete call")
        except BaseException as exc:
            self.stop()
            if row is not None:
                row["error"] = type(exc).__name__
            raise
        finally:
            if row is not None:
                row.setdefault("end_ns", self.now())
                with self.cv:
                    try:
                        self.record("finish", row)
                    except BaseException:
                        self.stop()
                        raise
                    finally:
                        self.free[model] += 1
                        self.cv.notify_all()


class BatchHarness(Harness):
    """Per-copy hooks for the owner's dual retrieval and pre-merge checkpoints."""

    def retrieve(self, s, queries, tag, rrf_k=60):
        admission = self.owner.admission
        with admission.cv:
            admission.check()
        require(s.qid == self.owner.qid and (queries or tag == "SEARCH_EXPANDED"), "retrieval binding")
        result = super().retrieve(s, queries, tag, rrf_k=rrf_k)
        self.owner.rounds.append(dict(tag=tag, queries=len(queries)))
        return result

    def scope_checkpoint(self, s, shared, view):
        pool, nodes, facets = shared
        event = s.events[-1]
        require(self.owner.pre_merge is None and s.qid == self.owner.qid and view == "G"
                and event["stage"] == "scope_pool" and event["eligible"] == list(pool)
                and event["facets"] == facets, "scope binding")
        record = dict(events=len(s.events), answer=s.answer, evidence=s.evidence, done=s.done,
                      pool=list(pool), nodes=list(nodes), view=view)
        self.owner.pre_merge = sha256(line(record).encode()).hexdigest()


class Question:
    """Bound methods carry identity into every inner pool, including newly built verifiers."""

    def __init__(self, admission, qid, cfg):
        self.admission, self.qid, self.cfg = admission, qid, cfg
        self.calls = {}
        self.writer = []
        self.rounds = []
        self.pre_merge = None

    def reserve(self, step, model, cap):
        # Called only under the shared admission lock.
        if step is None:
            require(not self.writer and len(self.calls) < meter._PER_QUESTION, "upstream budget")
            return f"U{len(self.calls) + 1:05d}"
        i = len(self.writer)
        require(i < len(STEPS) and step == STEPS[i], "writer order")
        require(model == (QWEN if i < 2 else GPT) and cap == CAP["write" if i < 2 else step],
                "writer binding")
        self.writer.append(step)
        return f"W{i + 1}"

    def upstream(self, req, timeout):
        with self.admission.request(self, req.data) as row:
            port = meter._PORTS[row["model"]]
            require(req.full_url == f"http://127.0.0.1:{port}/v1/chat/completions"
                    and not req.has_proxy() and not req.has_header("Host") and req.get_method() == "POST",
                    "invalid endpoint")
            with meter._open(req, timeout) as response:
                row["status"] = response.status
                require(response.status == 200, "upstream status")
                result = json.loads(response.read())
            meter._usage(row, result)
            require(meter._public_content(row, result) is not None, "invalid public response")
            return result, row["ticket"]

    def terminal(self, step, raw):
        with self.admission.request(self, raw, step) as row:
            meta = {}
            try:
                result = full_writer._local(self.cfg, "write" if step == "complete" else step,
                                            raw, transport_meta=meta)
            finally:
                row["status"] = meta.get("http_status")
            row.update({k: result[k] for k in ("prompt", "completion", "finish")})
            require(result["value"] is not None and not meter._PRIVATE.search(line(result["value"]))
                    and result["prompt"] + row["reserved"] <= 32768, "invalid writer response")
            return result

    def verify(self, state):
        """Bind by per-question ticket even for duplicate bodies or equal token counts."""
        stages = [e["stage"] for e in state.events]
        require(stages[0] == "plan" and stages.count("plan") == 1 and not state.events[0].get("replay")
                and [r["tag"] for r in self.rounds] == ["initial", "SEARCH_EXPANDED"]
                and self.rounds == [dict(tag=e["tag"], queries=len(e["queries"])) for e in state.events
                                    if e["stage"] == "retrieve" and e["tag"] in ("initial", "SEARCH_EXPANDED")]
                and self.pre_merge and stages.count("scope_merge") == 1
                and {"compose", "expand", "scope_pool", "reconsider_action"} <= set(stages)
                and any(e["stage"] == "scope_selection" and "complementary" in e for e in state.events)
                and any(e["stage"] == "scope_merge" and e["view"] == "G" for e in state.events),
                "incomplete B0.2 path")
        pending = self.calls.copy()
        writer = []
        ledger = []
        for index, event in enumerate(state.events):
            require(not event.get("error") and not event.get("verifier_unavailable"), "stage error")
            usage = event.get("usage")
            if not usage:
                continue
            if event["stage"].startswith("full_writer_"):
                writer.append(event["stage"].removeprefix("full_writer_"))
                ticket = f"W{len(writer)}"
                require(event["valid"] and event["request_sha256"] == pending[ticket]["request"],
                        "writer receipt")
            else:
                ticket = usage.pop("ticket")
            row = pending.pop(ticket)
            require(all(row[k] == usage[k] for k in ("model", "prompt", "completion"))
                    and row["finish"] == usage.get("finish", "stop") == "stop", "usage drift")
            ledger.append(dict(row, stage=event["stage"], event_index=index))
        last = state.events[-1]
        require(not pending and writer == self.writer and last["stage"] == "full_writer"
                and last["attempts"] == len(writer), "incomplete ledger")
        require(last["reason"] in ("delivered", "no_single_report", "empty_after_admission")
                and last["fallback"] == (last["reason"] != "delivered")
                and (not writer) == (last["reason"] == "no_single_report")
                and len(writer) in (0, 2, 3, 4) and (last["fallback"] or len(writer) == 4),
                "incomplete admission")
        return ledger

    def run(self, base, text, map_workers):
        h = copy(base)  # Share only retrieval resources.
        h.owner = self
        h.cfg = deepcopy(self.cfg)
        for role in ("llm", "verifier"):
            h.cfg[role]["transport"] = self.upstream
        h.llm = LLM(**h.cfg["llm"])
        with ThreadPoolExecutor(max_workers=map_workers or 1) as pool:
            if map_workers:
                h.study_maps = StudyMaps(pool, h.llm)
            try:
                state = h.run(self.qid, text, writer_backend=self.terminal)
                require(not map_workers or not h.study_maps.pending, "orphaned study map")
            except BaseException:
                self.admission.stop()  # Stop queued maps before joining their executor.
                raise
        require((state.qid, state.question) == (self.qid, text), "question drift")
        ledger = self.verify(state)
        row = export.render(state, self.cfg["team_id"], self.cfg["submission_id"],
                            self.cfg["export"]["citation_field"])
        require(row["sentences"] and row["references"] and not export.verbatim_issues(state)
                and not export.audit([row])["warnings"], "invalid export")
        return state, row, ledger


class Retrieval:
    """Keep dense search and reranking mutually exclusive within the same app budget."""

    def __init__(self, base):
        self.dense, self.encoder = base.dense, base.encoder
        self.lock = Lock()

    def search(self, question, depth):
        with self.lock:
            return self.dense.search(question, depth)

    def score(self, query, texts):
        with self.lock:
            return self.encoder.score(query, texts)


def client_profile(ledgers, ready, end, limits):
    """Time integration over [ready, export). This measures outstanding requests only."""
    rows = [r for ledger in ledgers for r in ledger]
    span = end - ready

    def profile(records):
        edges = sorted([(r["sent_ns"], 1) for r in records] + [(r["end_ns"], -1) for r in records])
        width = peak = active = area = 0
        last = ready
        for at, change in edges:
            require(last <= at <= end, "clock drift")
            area += (at - last) * width
            if width:
                active += at - last
            width += change
            peak = max(peak, width)
            last = at
        require(width == 0, "open interval")
        return dict(attempts=len(records), prompt=sum(r["prompt"] for r in records),
                    completion=sum(r["completion"] for r in records), peak=peak, mean=area / span,
                    active_ns=active, idle_ns=span - active,
                    sum_wait_ns=sum(r["guard_ns"] - r["queued_ns"] for r in records),
                    sum_guard_ns=sum(r["admitted_ns"] - r["guard_ns"] for r in records))

    models = {m: profile([r for r in rows if r["model"] == m]) for m in limits}
    require(all(p["peak"] <= limits[m] for m, p in models.items()), "concurrency drift")
    total = profile(rows)
    return dict(span_ns=span, total=total, models=models,
                overlap_ns=sum(p["active_ns"] for p in models.values()) - total["active_ns"])


def reconcile(path, ledgers):
    """A success requires the on-disk starts, completions and science events to agree."""
    calls = {(r["qid"], r["ticket"]): r for ledger in ledgers for r in ledger}
    require(len(calls) == sum(map(len, ledgers)), "duplicate ticket")
    start_keys = {"qid", "ticket", "model", "step", "request", "queued_ns", "guard_ns",
                  "admitted_ns", "reserved"}
    pending = set()
    with path.open() as journal:
        for raw in journal:
            row = json.loads(raw)
            key = row["qid"], row["ticket"]
            event = row.pop("event")
            require(key in calls and all(calls[key][k] == v for k, v in row.items()), "receipt drift")
            if event == "start":
                require(row.keys() == start_keys and key not in pending, "invalid start")
                pending.add(key)
            else:
                require(event == "finish" and key in pending and
                        row.keys() == calls[key].keys() - {"stage", "event_index"}, "unpaired completion")
                pending.remove(key)
                del calls[key]
    require(not calls and not pending, "missing receipts")


def run_batch(cfg, questions, out, *, guard, permit, workers, qwen, gpt, map_workers=0):
    """Run a finite, prevalidated question list. The caller owns the cold clock and teardown.

    guard() and permit(raw) must raise on rejection. Both run under the admission lock.
    Client widths control outstanding HTTP calls, never the server configuration.
    """
    origin = time.monotonic_ns()
    cfg = deepcopy(cfg)
    questions = tuple(questions)
    require(cfg == b02_config() and sha256(line(cfg).encode()).hexdigest() == RESOLVED,
            "expected frozen B0.2 configuration")
    require(callable(guard) and callable(permit), "owner callbacks required")
    for width, low, high in ((workers, 1, 16), (qwen, 1, 64), (gpt, 1, 64), (map_workers, 0, 8)):
        require(type(width) is int and low <= width <= high, "invalid client width")
    ids = [qid for qid, _ in questions]
    require(1 <= len(ids) <= meter._MAX_QUESTIONS and len(ids) == len(set(ids))
            and all(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", qid) and isinstance(text, str)
                    and text.strip() for qid, text in questions), "invalid questions")
    guard()
    out = Path(out)
    out.mkdir(mode=0o700, exist_ok=False)
    (out / "traces").mkdir()
    limits = {QWEN: qwen, GPT: gpt}
    metadata = dict(baseline_commit=BASE, resolved=RESOLVED, runner_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                    input_sha256=sha256(line(questions).encode()).hexdigest(),
                    workers=workers, map_workers=map_workers, limits=limits, origin_ns=origin)
    results = [None] * len(ids)
    with (out / "attempts.jsonl").open("x") as journal:
        admission = Admission(origin, journal, guard, permit, limits)
        base = BatchHarness(cfg)
        require(base.pubmed and base.pmc and base.dense and base.encoder, "missing retrieval assets")
        base.dense = base.encoder = Retrieval(base)
        metadata["ready_ns"] = admission.now()

        def one(slot):
            qid, text = questions[slot]
            try:
                with admission.cv:
                    admission.check()
                start = admission.now()
                question = Question(admission, qid, cfg)
                state, row, ledger = question.run(base, text, map_workers)
                trace = dict(state.to_json(), cost=state.cost(), verbatim_issues=[])
                encoded = json.dumps(trace, ensure_ascii=False, allow_nan=False)
                require(not meter._PRIVATE.search(encoded) and not meter._PRIVATE.search(line(row)),
                        "private output")
                payload = encoded.encode()
                with (out / "traces" / f"{qid}.json").open("xb") as f:
                    f.write(payload)
                detail = dict(qid=qid, start_ns=start, end_ns=admission.now(), attempts=len(ledger),
                              pre_merge=question.pre_merge, rounds=question.rounds,
                              trace_sha256=sha256(payload).hexdigest(),
                              writer=state.events[-1]["reason"],
                              scope_fallback=next(e["fallback"] for e in state.events if e["stage"] == "scope_merge"))
                return row, ledger, detail
            except BaseException:
                admission.stop()
                raise

        # Refill on completion, independent of earlier slow slots. Join in input order.
        with ThreadPoolExecutor(workers) as pool:
            pending, slot = {}, 0
            try:
                while pending or slot < len(ids):
                    while slot < len(ids) and len(pending) < workers:
                        pending[pool.submit(one, slot)] = slot
                        slot += 1
                    for future in wait(pending, return_when=FIRST_COMPLETED).done:
                        results[pending.pop(future)] = future.result()
            except BaseException:
                admission.stop()
                raise
        admission.check()
        require(admission.free == limits and not any(admission.queues.values()), "unfinished calls")

    rows, ledgers, details = zip(*results, strict=True)
    require(not export.audit(rows)["warnings"], "batch export")
    reconcile(out / "attempts.jsonl", ledgers)
    with (out / "ledger.jsonl").open("x") as f:
        for ledger in ledgers:
            for record in ledger:
                f.write(line(record) + "\n")
    guard()
    with (out / "answers.jsonl").open("x") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    metadata.update(questions=details, export_ns=admission.now())
    metadata["client"] = client_profile(ledgers, metadata["ready_ns"], metadata["export_ns"], limits)
    metadata["digests"] = {name: sha256((out / name).read_bytes()).hexdigest()
                           for name in ("answers.jsonl", "ledger.jsonl", "attempts.jsonl")}
    guard()
    with (out / "manifest.tmp").open("x") as f:
        f.write(line(metadata) + "\n")
    (out / "manifest.tmp").rename(out / "manifest.json")
    return metadata
