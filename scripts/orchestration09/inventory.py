"""Offline wiring for the unchanged full Harness. No endpoint option, model/index or real inputs."""

from pathlib import Path
import os, sys, time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from broker import Broker, Limits, Halt, Receipt, need, sha, raw, Q, G, MODELS, NS


def offline():
    need(
        sys.flags.isolated
        and sys.dont_write_bytecode
        and not sys.flags.optimize
        and os.environ.get("CUDA_VISIBLE_DEVICES") == ""
        and os.environ.get("HF_HUB_OFFLINE") == "1"
        and os.environ.get("TRANSFORMERS_OFFLINE") == "1",
        "offline_interpreter",
    )

    def audit(e, a):
        if e.startswith(
            ("socket.", "http.client.", "subprocess.", "os.system", "fcntl.flock", "fcntl.lockf")
        ):
            raise PermissionError("offline_only")
        if e == "import" and a[0].split(".")[0] in {
            "torch",
            "sglang",
            "transformers",
            "a100_service_guard",
        }:
            raise PermissionError("no_runtime")
        if e == "open" and isinstance(a[0], (bytes, str)):
            path = os.fsdecode(a[0])
            if path.startswith(
                ("/dev/nvidia", "/proc/driver/nvidia", "/dev/dri", "/dev/kfd")
            ) or path.endswith((".safetensors", ".gguf", ".pt")):
                raise PermissionError("asset")
            if a[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR):
                raise PermissionError("no_files")

    sys.addaudithook(audit)
    sys.path.insert(0, str(ROOT))


offline()
import argparse, json, threading
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar, copy_context
from unittest.mock import patch
from medharness import (
    pipeline,
    export,
    prompts,
    expansion,
    claims,
    adaptive,
    result_memory,
    grounding,
    report_reader as rr,
    study_binding as sb,
    scope_synthesis as sc,
    full_writer as fw,
    _writer_contract as protocol,
    comparison_completion as comparison,
    llm,
)

SLOT = ContextVar("slot")
BRANCH = ContextVar("report", default=None)
COLORS = ("green", "blue", "orange", "red", "gold", "black", "purple", "silver")


def graph(n):
    # Exact exercised route. Other configurations must compile their own conditional graph;
    # never silently waive a missing predecessor or drop a model request.
    need(type(n) is int and 2 <= n <= 8, "reports")
    g = {}

    def add(node, model, *parents):
        g[node] = (model, parents)

    add("plan", Q)
    add("draft", Q, "plan")
    add("draft_verify", Q, "draft")
    add("expand", Q, "draft_verify")
    add("result_memory", Q, "expand")
    add("claim_check", G, "result_memory")
    add("reconcile", Q, "claim_check")
    for i in range(n):
        add(f"read.{i}", Q, "reconcile")
        add(f"check.{i}", G, f"read.{i}")
    add("report_merge", Q, *(f"check.{i}" for i in range(n)))
    for i in range(n):
        add(f"map.{i}", Q, "report_merge")
    add("study_pick", Q, *(f"map.{i}" for i in range(n)))
    for i in range(n):
        add(f"study_check.{i}", G, "study_pick")
    add("scope_review", Q, *(f"study_check.{i}" for i in range(n)))
    add("scope_pick", Q, "scope_review")
    add("scope_revision", Q, "scope_pick")
    add("scope_appeal", G, "scope_revision")
    add("contrast", Q, "scope_appeal")
    add("contrast_check", G, "contrast")
    add("write", Q, "contrast_check")
    add("complete", Q, "write")
    add("local", G, "complete")
    add("whole", G, "local")
    return g


def line(slot, i):
    return f"Warehouse lot {slot} stores the quartz tiles on the {COLORS[i]} rack."


def key(slot, i):
    return f"lot{slot}_rack{i}"


def inventory(n):
    need(type(n) is int and 1 <= n <= 116, "questions")
    return tuple(
        (f"lot{i}", f"Compare the quartz tile storage racks in warehouse lot {i}.", 3 + i % 3)
        for i in range(n)
    )


def settings(workers):
    # Branch exercise, not a replacement for a scientific TOML or a deployment recipe.
    return dict(
        team_id="inventory",
        submission_id="offline",
        llm=dict(model=Q, base_url="memory://qwen", thinking=False),
        verifier=dict(model=G, base_url="memory://gpt", reasoning_effort="low"),
        policy=dict(name="s0", max_rounds=0),
        retrieval=dict(docs=8),
        select=dict(spans=8, max_per_doc=1),
        expansion=dict(limit=1),
        compose=dict(
            min_sentences=1, max_sentences=10, verify="llm", precise=True, check_intervals=True
        ),
        focus=dict(max_sentences=10),
        claim_verification=dict(workers=workers),
        report_reader=dict(workers=workers),
        study_binding=dict(workers=workers, checks=16, retries=8),
        scope_synthesis=dict(view="G"),
        full_writer=dict(enabled=True, order="uses_first", revision="preserve_explicit"),
    )


class Inventory(pipeline.Harness):
    def __init__(self, cfg, items):
        self.cfg = cfg
        self.items = items
        self.llm = llm.LLM(**cfg["llm"])

    def retrieve(self, s, queries, tag, rrf_k=60):
        # The extension is actually requested; the second in-memory search has no novel documents.
        slot = SLOT.get()
        qid, text, n = self.items[slot]
        need((s.qid, s.question) == (qid, text), "wrong_slot")
        rid = str(len(s.rounds))
        s.rounds.append(dict(queries=queries, tag=tag))
        top = []
        for i in range(n):
            k = key(slot, i)
            score = 1 / (i + 1)
            doc = s.docs.setdefault(
                k,
                self._doc(
                    dict(
                        pmid=k,
                        title=f"{COLORS[i].title()} quartz rack",
                        abstract=line(slot, i),
                        year=2020,
                    )
                ),
            )
            doc["rounds"][rid] = score
            top.append((k, score))
        s.log("retrieve", time.time(), top=top, tag=tag)


class ContextPool(ThreadPoolExecutor):
    def submit(self, fn, /, *args, **kwargs):
        return super().submit(copy_context().run, fn, *args, **kwargs)


def tag_branch(fn, get):
    def wrapped(*args, **kwargs):
        slot = SLOT.get()
        k = get(args)
        i = int(k.rsplit("rack", 1)[1])
        need(k == key(slot, i), "foreign_report")
        tok = BRANCH.set(i)
        try:
            return fn(*args, **kwargs)
        finally:
            BRANCH.reset(tok)

    return wrapped


def stage(system):
    simple = {
        prompts.PLAN_SYSTEM: "plan",
        prompts.VERIFY_SYSTEM: "draft_verify",
        expansion.SYSTEM: "expand",
        result_memory._READ: "result_memory",
        grounding._SYSTEM: "claim_check",
        adaptive.MERGE: "reconcile",
        rr._SCOPE_MERGE: "report_merge",
        sb._PICK: "study_pick",
        sc._SCOPE: "scope_review",
        sc._SELECT: "scope_pick",
        sc._PRUNE: "scope_revision",
        sc._REVIEW: "scope_appeal",
        sc._RELATE: "contrast",
        sc._AUDIT: "contrast_check",
        protocol.WRITE: "write",
        comparison.PRESERVE_EXPLICIT: "complete",
        protocol.ATOM: "local",
        protocol.WHOLE: "whole",
    }
    if system.startswith(prompts.COMPOSE_SYSTEM):
        return "draft"
    if system in simple:
        return simple[system]
    branches = {rr._READ: "read", rr._CHECK: "check", sb._MAP: "map", sb._VERIFY: "study_check"}
    need(system in branches and BRANCH.get() is not None, "unexpected_stage")
    return f"{branches[system]}.{BRANCH.get()}"


def answer(ticket, body, fault):
    tag = ticket.node.split(".")[0]
    text = body["messages"][1]["content"]
    slot = ticket.slot
    if tag == "plan":
        return dict(facets=["quartz storage racks"], queries=["quartz tile storage"], min_year=None)
    if tag == "draft":
        return dict(sentences=[dict(text=line(slot, 0), evidence=["E1"])])
    if tag == "draft_verify":
        return dict(supported=True)
    if tag == "expand":
        return dict(searches=[dict(query="warehouse comparison shelves", gap="other racks")])
    data = json.loads(text)
    if tag == "result_memory":
        return dict(results=[])
    if tag == "claim_check":
        return dict(status="supported", issue="", repair="")
    if tag == "reconcile":
        return dict(answer=list(data["sentences"]))
    if tag in ("read", "map"):
        i = int(ticket.node.split(".")[1])
        need(data["lines"]["2"] == line(slot, i), "cross_slot")
        result = dict(findings=[dict(text=line(slot, i), result=[2], context=[])])
        if tag == "map":
            result.update(name="", identity=0, **{role: 0 for role in sb._ROLES})
        return result
    if tag in ("check", "study_check", "contrast_check"):
        return dict(supported=True, reason="")
    if tag == "report_merge":
        return dict(ids=list(data["facts"]))
    if tag in ("study_pick", "scope_pick"):
        return dict(ids=list(data["candidates"]))
    if tag == "scope_review":
        return dict(facets=[dict(part="racks", ids=list(data["options"]))])
    if tag == "scope_revision":
        return dict(violations=[dict(id=next(iter(data["proposals"])), reason="verify location")])
    if tag == "scope_appeal":
        return dict(violations=[])
    if tag == "contrast":
        a, b = list(data["records"])[:2]
        return dict(
            left=a,
            right=b,
            kind="agree",
            text="Both inventory logs record quartz tiles on storage racks.",
        )
    if tag == "write":
        return dict(sentences=[dict(uses=[r["id"]], text=r["text"]) for r in data["cards"]])
    if tag == "complete":
        return {r["position"]: r["draft"] for r in data["positions"]}
    if tag == "local":
        return dict(
            sentences=[
                dict(
                    index=r["index"],
                    supported=not (fault == "reject_one" and r["index"] == 1),
                    defect="",
                )
                for r in data["cases"]
            ]
        )
    need(
        tag == "whole" and (fault != "reject_one" or all(r["index"] != 1 for r in data["answer"])),
        "unfiltered_whole",
    )
    return dict(reject=[], residual_safe=fault != "unsafe", defect="")


class Resident:
    """One memory-only responder per model, reused across the whole finite manifest."""

    def __init__(self, model, fault, hook):
        self.model = model
        self.fault = fault
        self.hook = hook

    def __call__(self, t, request, deadline):
        need(t.model == self.model and sha(request) == t.request, "cross_model")
        if self.hook:
            self.hook(t, deadline)
        fault = self.fault if t.slot == 0 else "none"
        if fault == "unknown" and t.node == "whole":
            raise OSError("lost")
        body = json.loads(request)
        value = answer(t, body, fault)
        return Receipt(t.uid, self.model, t.request, raw(value))


@contextmanager
def connect(broker):
    # In this private CLI only: replace BOTH transport surfaces, not the verifier algorithms.
    def upstream(request, *args, **kwargs):
        from io import BytesIO

        need(request.type == "memory" and request.get_method() == "POST", "memory_only")
        payload = json.loads(request.data)
        model = payload["model"]
        node = stage(payload["messages"][0]["content"])
        need(request.host == ("qwen" if model == Q else "gpt"), "transport_route")
        value = broker.call(SLOT.get(), node, model, request.data)
        reply = dict(
            model=model,
            usage=dict(prompt_tokens=1, completion_tokens=1),
            choices=[dict(finish_reason="stop", message=dict(content=value.decode()))],
        )
        return BytesIO(raw(reply))

    def writer(cfg, role, body, **kw):
        data = json.loads(body)
        node = stage(data["messages"][0]["content"])
        need(not kw and role == ("write" if node in ("write", "complete") else node), "writer_role")
        value = broker.call(SLOT.get(), node, data["model"], body)
        return dict(value=json.loads(value), prompt=1, completion=1, finish="stop")

    with ExitStack() as stack:

        def replace(module, k, v):
            stack.enter_context(patch.object(module, k, v))

        for mod in (rr, sb, sc, claims, result_memory, adaptive):
            replace(mod, "ThreadPoolExecutor", ContextPool)
        replace(rr, "inspect_report", tag_branch(rr.inspect_report, lambda a: a[3][0]["key"]))
        replace(sb, "map_report", tag_branch(sb.map_report, lambda a: a[1][0]["key"]))
        replace(sb, "check", tag_branch(sb.check, lambda a: a[1]["key"]))
        original = llm.LLM.chat

        def once(self, messages, schema=None, max_tokens=None, temperature=None, retries=4):
            return original(self, messages, schema, max_tokens, temperature, retries=1)

        replace(llm.urllib.request, "urlopen", upstream)
        replace(llm.LLM, "chat", once)
        replace(fw, "_local", writer)
        yield


def state_hash(state):
    # Exact order, choices, citations, state and checks retained. Only recorded durations vary.
    def clean(v):
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items() if k not in {"seconds", "elapsed"}}
        if isinstance(v, (list, tuple)):
            return [clean(x) for x in v]
        return v

    return sha(raw(clean(state.to_json())))


def run(n, limits=Limits(), fault="none", hook=None):
    origin = time.monotonic_ns()
    items = inventory(n)
    need(fault in ("none", "unsafe", "reject_one", "unknown"), "fault")
    services = {k: Resident(k, fault, hook) for k in MODELS}
    graphs = [graph(x[2]) for x in items]
    broker = Broker(graphs, services, limits, origin)
    h = Inventory(settings(limits.reports), items)
    result = [None] * n
    submitted = 0

    def one(slot):
        qid, question, k = items[slot]
        tok = SLOT.set(slot)
        try:
            broker.register(slot)
            state = h.run(qid, question)
            with broker.cv:
                broker.check()
            summary = state.events[-1]
            need(summary["stage"] == "full_writer" and "error" not in summary, "writer_failure")
            papers = [e["key"] for e in state.events if e["stage"] == "report_read"]
            need(
                papers == [key(slot, i) for i in range(k)]
                and all(
                    e.get("accepted")
                    for e in state.events
                    if e["stage"] in ("report_check", "study_check")
                ),
                "report_join",
            )
            need(not export.verbatim_issues(state) and state.answer, "invalid_export")
            row = export.render(state, "inventory", "offline")
            need(not export.audit([row])["warnings"], "audit")
            fingerprint = sha(raw(row))
            evidence = state_hash(state)
            broker.export(slot, fingerprint, evidence)
            return dict(
                slot=slot,
                signature=fingerprint,
                state_hash=evidence,
                papers=papers,
                refs=len(row["references"]),
                fallback=summary["fallback"],
                reason=summary["reason"],
                kept=summary["final_indices"],
                stages=[e["stage"] for e in state.events],
            )
        except BaseException as e:
            broker.abort(str(e) if type(e) is Halt else type(e).__name__)
            raise
        finally:
            SLOT.reset(tok)

    try:
        with broker, connect(broker), ThreadPoolExecutor(max_workers=limits.questions) as pool:
            pending = {}
            while pending or submitted < n:
                while submitted < n and len(pending) < limits.questions:
                    with broker.cv:
                        broker.check()
                    pending[pool.submit(one, submitted)] = submitted
                    submitted += 1
                done, _ = wait(
                    pending,
                    return_when=FIRST_COMPLETED,
                    timeout=max(0, (broker.until - time.monotonic_ns()) / NS),
                )
                if not done:
                    broker.abort("deadline")
                    raise Halt("deadline")
                for f in done:
                    result[pending.pop(f)] = f.result()
    except BaseException:
        if not broker.first:
            raise
        if fault != "unknown" and broker.first != "deadline":
            raise
    return broker, result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--n", type=int, required=True)
    parser.add_argument("--journal", action="store_true")
    args = parser.parse_args()
    b, rows = run(args.n)
    from replay import replay

    status = replay(b.log, b.graphs, b.l, rows)
    output = dict(
        synthetic=True,
        service_measured=False,
        sla=None,
        completed=status["exported"],
        calls=len(b.seen),
        peak=dict(b.peak),
        first=b.first,
        rows=rows,
        replay=status,
    )
    if args.journal:
        output["events"] = b.log
    print(raw(output).decode())
    if not status["clean"]:
        raise SystemExit(2)
