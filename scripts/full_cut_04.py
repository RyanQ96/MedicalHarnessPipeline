"""Offline only: prove historical logical Writer cuts, never dispatch or infer votes.

Run in an isolated, single-use Python process. The trace is the historical
control, NOT an attestation for a live chain, model instance, or transport.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys
import tomllib
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
D = ROOT.parent
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

import medharness
from medharness import (
    _writer_contract as p,
    comparison_completion as cmp,
    export,
    full_writer as fw,
    grounding,
    question_scope,
    reconsider,
    relation_completion as rel,
    scope_synthesis as scope,
)
from medharness.pipeline import State
from jsonschema import Draft202012Validator

BASE = "6b5c4c1033c2378a0538d5bef91f7c047e24b73f"
NEW = "6d9774ebdaf24347eefc82c35b791f2218102350"
PARENT = ROOT / "data/local/timing/control-6b5c4c1"
OLD = {
    "full_writer": "4fc1795ba22714fa47fb99008c4c274f5a5e043a05fa0b203bb430eb2eac742f",
    "comparison_completion": "e1b42ceb81cf17d93cc4506cc905ba49019ef8b1ca7765c34aa5d783bb0af67e",
}
PINS = {
    "full_writer": "5215b206cc70b63efcf2aeb0a37ad3b17b801e54b3cade09be5a6c1d75e793f6",
    "comparison_completion": "d975b687df44cd4bd06539752740ea1efc4693139fee6ca93df9fd4e6ecb7a3d",
    "_writer_contract": "021271fdfe2eecb925bd0ec5157bb48d55a746b090180d7c24b5ad4ea9a53f70",
    "relation_completion": "b492505a6cb8cfa529473e41819eaa7c42275318b95c78e39c4440bd1fee0810",
    "relation_witnesses": "38ee255a94e6f310f0533b83cef79e1afe221de6f6933c248f9e821b4fa6f017",
    "pipeline": "b7a36cdb991f45ef53694f21d1fd527243a3f8cd512aaba4571f5bf2fff9ebe1",
    "scope_synthesis": "9ed1dd1c8cf150f925920c1ca24caede888190970437d3456e4b43653da10d3a",
    "reconsider": "c639f7317939e7219f913e59d4718b65e2914d0352f2382596dacc3da15745bc",
    "export": "cd00999f10238a78b497c944f3bef964f8fc096f8c20fb81c7b9d37864d2e778",
    "grounding": "508830eab1c109bdb1ff5fe545a0255010457b722edf14f7f01e8b5c75047127",
}
CFG = ROOT / "configs/full_quality_1224.toml"
CFG_SHA = "47348d83e4ddeebbe6001dcb91f2f8d4018c1303849a44cd40a71a64044d891c"
# Direct hashes resolved from intake 131cbbfd...; no need to open any other cell.
SOURCES = (
    (
        "W12_EXT_01",
        "ef2e86dfcd24a4a62af990fa8ef2af75c25dcd5a97f5c68e37416758e433a937",
        "scope-A1-proof-b-01",
        "scope_pick",
        "61605383f2a819e969c59825a429f3ef50ab657d31a0c23e70e05b46927f9abd",
    ),
    ("W16_EXT_03", "be069ee0c4fc6b47c3a299e8febc1a2391d3714eeed9fbc7bc3b8e90ae8ecd58", None, None, None),
    (
        "W14_EXT_11",
        "097308a5cf37f2baa9da6ffbcd579434be7e108dae84450d37446cf66f642ee8",
        "rel-complete-A3-live-01",
        "full_writer_write",
        "a57b143034657a1cd04241b38c8c89e1e14e00b5b65ab022a8b060a32a3e0e58",
    ),
    ("W17_EXT_07", "9e265bf7d5727bd86fb35e1ca391385938c9c2c44b025cf86d9bad6ae4910365", None, None, None),
)
TAGS = ("write", "complete", "local", "whole")
# Output pins only: computed after deriving the branch, never used to choose a route.
SEALS = {
    1: "bb3d92379e45a6acd490839e29693c12834867afb28ff6cadcd52737c0567a47",
    2: "972c49fdebd216e32bec4409dae0301fc235717cdaaba9de230e4e76ce67d8f8",
    4: "d0944dd4b2ba77b4bba9d3cca49f691866894214d65ca86a4357613bca8b80e1",
}


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def pin(obj):
    return digest(compact(obj))


def need(ok, why):
    if not ok:
        raise ValueError(why)


def same(a, b, why):
    need(compact(a) == compact(b), why)


def checked(path, expected):
    need(path.resolve() == path and path.is_file(), "path")
    raw = path.read_bytes()
    need(digest(raw) == expected, "pin:" + path.name)
    return raw


def parent(name):
    path = PARENT / (name + ".py")
    module = ModuleType("medharness._parent_" + name)
    module.__package__ = "medharness"
    exec(compile(checked(path, OLD[name]), str(path), "exec"), module.__dict__)
    return module


def paths(i):
    q, sha, folder, stage, suffix = SOURCES[i - 1]
    source = D / "e2e-24554/data/proof-b/run/traces" if i == 1 else D / "audit-five-01" / q / "handoff"
    return source / (q + ".json"), (D / folder / "actual.json" if folder else None)


ALLOWED = {p for i in range(1, len(SOURCES) + 1) for p in paths(i) if p}
ALLOWED.update(PARENT / (n + ".py") for n in OLD)
ALLOWED.update(ROOT / "medharness" / (n + ".py") for n in PINS)
ALLOWED.add(CFG)


def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "fcntl.", "os.exec", "os.spawn")) or event in (
        "os.system",
        "os.fork",
        "os.listdir",
        "os.scandir",
        "os.remove",
        "os.rename",
        "os.mkdir",
    ):
        raise PermissionError("offline")
    if event == "open" and (args[1] != "r" or not isinstance(args[0], str) or Path(args[0]) not in ALLOWED):
        raise PermissionError("outside audit")


def read_slot(i):
    q, sha, folder, stage, suffix = SOURCES[i - 1]
    path, extra = paths(i)
    trace = json.loads(checked(path, sha), object_pairs_hook=fw._unique)
    need(trace["qid"] == q, "qid")
    events = trace["events"]
    result = trace["answer"]
    rendered = None
    if extra:
        doc = json.loads(checked(extra, suffix), object_pairs_hook=fw._unique)
        (cut,) = [j for j, e in enumerate(events) if e["stage"] == stage]
        old, added = events[cut:], doc["events"]
        same([e["stage"] for e in old], [e["stage"] for e in added], "suffix order")
        if stage == "full_writer_write":
            for name in ("original", "prior_evidence", "field_order", "aliases", "uses", "first_draft"):
                same(old[-1][name], added[-1][name], "shared first draft")
            same(old[0]["request_sha256"], added[0]["request_sha256"], "shared write")
            for k in ("model", "prompt", "completion"):
                same(old[0]["usage"][k], added[0]["usage"][k], "shared usage")
        events = events[:cut] + added
        result, rendered = doc["answer"], doc["export"]
    need(
        [e["stage"] for e in events[-5:]] == ["full_writer_" + t for t in TAGS] + ["full_writer"],
        "writer order",
    )
    need(not any(e["stage"].startswith("full_writer") for e in events[:-5]), "second writer")
    same(events[-1]["admitted"], result, "historical final")
    return trace, events, rendered


def usage(events):
    us = [x["usage"] for x in events if x.get("usage")]
    return dict(
        n=len(us),
        p=sum(u["prompt"] for u in us),
        c=sum(u["completion"] for u in us),
        s=round(sum(u["seconds"] for u in us), 3),
    )


def public_event(e):
    return {k: v for k, v in e.items() if k != "seconds"}


def before(trace, events, config):
    """Derive evidence from ordered selection/merges; replay only logged scope decisions.

    Docs, spans, rounds and plan are the pinned historical state, not a claim that
    the initial retrieval can be replicated today. No prepare/search/LLM path.
    """
    prior = events[:-5]
    (j,) = [j for j, e in enumerate(prior) if e["stage"] == "scope_pool"]
    k = max(n for n, e in enumerate(prior[:j]) if e["stage"] == "select")
    selected = prior[k]
    evidence = selected["spans"] + selected.get("retained_for_verification", [])
    answer = None
    for e in prior[k + 1 : j]:
        if e["stage"] == "claim_decision" and e["result"]:
            evidence = evidence + e["result"]["spans"]
        if e["stage"] in ("report_merge", "study_merge"):
            answer = [e["options"][i] for i in e["selected"]]
            same(answer, e["answer"], "merge order")
            evidence = evidence + [sid for row in answer for sid in row["spans"]]
    need(answer, "missing merge")
    st = State(
        **{
            key: trace[key]
            for key in State.__dataclass_fields__
            if key not in ("events", "answer", "evidence")
        },
        events=prior[: j + 1],
        answer=answer,
        evidence=list(dict.fromkeys(evidence)),
    )
    pool = prior[j]
    (selection,) = [e for e in st.events if e["stage"] == "scope_selection"]
    same(selection["papers"], pool["new_reports"], "scope selection")
    need("complementary" in selection, "selection variant")
    cand = scope.eligible_candidates(st, question_scope.years(st.question).accepts)
    same(cand, pool["candidates"], "candidate order")
    (review,) = [e for e in st.events if e["stage"] == "scope_review"]
    facets = scope.clean_facets(review["response"], cand)
    same(facets, pool["facets"], "facets")
    ids = {i for f in facets for i in f["ids"]}
    eligible = {i: row for i, row in cand.items() if i in ids}
    same(list(eligible), pool["eligible"], "eligible order")
    nodes = {e["key"]: e for e in st.events if e["stage"] == "study_map"}
    cfg = dict(
        focus=dict(max_sentences=10),
        scope_synthesis=config["scope_synthesis"],
        reconsider=dict(mode="check", confirm=True),
        verifier={},
    )
    harness = SimpleNamespace(cfg=cfg, llm=None)

    def recorded(state, llm, stage, system, data, schema, limit):
        e = prior[len(state.events)]
        need(e["stage"] == stage and not e["error"] and e.get("usage"), "upstream reply")
        state.events.append(e)
        return e["response"]

    with (
        patch.object(scope, "_call", recorded),
        patch.object(scope, "LLM", object),
        patch.object(reconsider, "LLM", object),
    ):
        scope.finish(harness, st, (eligible, nodes, facets), "G")
        reconsider.run(harness, st)
    same(
        [public_event(e) for e in st.events[j + 1 :]],
        [public_event(e) for e in prior[j + 1 :]],
        "upstream transition",
    )
    same(st.answer, events[-1]["original"], "writer input")
    same(st.evidence, events[-1]["prior_evidence"], "evidence order")
    need(all(k in st.spans for k in st.evidence), "missing span")
    st.events = prior
    return st


def draft_value(w):
    out = []
    for keys, uses, row in zip(w["field_order"], w["uses"], w["first_draft"], strict=True):
        need(len(keys) == 2 and set(keys) == {"uses", "text"}, "field order")
        vals = dict(uses=uses, text=row["text"])
        out.append({k: vals[k] for k in keys})
    return dict(sentences=out)


def bound(rows, aliases):
    return [dict(text=r["text"], spans=[aliases[s] for s in r["source_ids"]]) for r in rows]


def system_only(control, treatment):
    a, b = json.loads(control), json.loads(treatment)
    need(a["messages"][0] == dict(role="system", content=cmp.PRESERVE_EXPLICIT), "ordinary system")
    need(b["messages"][0] == dict(role="system", content=cmp.COMPARISON_FIDELITY), "new system")
    a["messages"][0]["content"] = cmp.COMPARISON_FIDELITY
    need(control != treatment and compact(a) == treatment, "non-system change")


class Cut(BaseException):
    pass


def capture(writer, completion, st, option, charges, draft, decision, stop):
    """Use the actual dispatch code. Only known parsed values cross this shim.

    valid=True entails finish == stop in the pinned ask(). The new elapsed
    fields from this local replay are discarded. No Local/Whole reply is made.
    """
    local = State(**{**vars(st), "events": list(st.events)})
    wires = {}

    def backend(tag, raw):
        need(tag == TAGS[len(wires)], "dispatch order")
        wires[tag] = raw
        if tag == stop:
            raise Cut
        charge = charges[len(wires) - 1]
        need(
            tag in ("write", "complete")
            and charge["tag"] == tag
            and charge["valid"] is True
            and digest(raw) == charge["request_sha256"],
            "unattested value",
        )
        u = charge["usage"]
        need(u["model"] == p.QWEN, "historical role")
        return dict(
            prompt=u["prompt"],
            completion=u["completion"],
            finish="stop",
            value=draft if tag == "write" else decision,
        )

    with patch.object(medharness, "comparison_completion", completion):
        try:
            writer.deliver(SimpleNamespace(cfg=dict(full_writer=option)), local, backend=backend)
        except Cut:
            need(list(wires)[-1] == stop, "cut")
            return wires
    raise ValueError("no cut")


@dataclass(frozen=True, repr=False)
class Boundary:
    slot: int
    before_writer: bytes
    write: bytes
    draft: bytes
    write_usage: bytes
    control: bytes
    treatment: bytes
    receipt: dict


def receipt_for(i, st, raw, wires, draft, charges, new):
    q, sha, _, _, suffix = SOURCES[i - 1]
    payload, aliases, _ = fw.project(st)
    uses = [s["uses"] for s in draft["sentences"]]
    first = bound(fw.expand(payload, draft), aliases)
    rec = dict(
        slot=i,
        qid_sha256=pin(q),
        trace_sha256=sha,
        suffix_sha256=suffix,
        before_writer_sha256=digest(raw),
        write_sha256=digest(wires["write"]),
        draft_sha256=pin(draft),
        write_usage_sha256=pin(charges[0]["usage"]),
        control_sha256=digest(wires["complete"]),
        treatment_sha256=digest(new),
        valid=charges[0]["valid"],
        uses_sha256=pin(uses),
        first_draft_sha256=pin(first),
        field_order_sha256=pin([list(s) for s in draft["sentences"]]),
        aliases_sha256=pin(aliases),
        upstream=usage(st.events),
        preserved=usage(st.events + charges[:1]),
        charges=charges,
    )
    return dict(rec, seal=pin(rec))


def verify_cut(cut):
    """Check the externally pinned component manifest, not a self-asserted seal."""
    need(type(cut) is Boundary and type(cut.slot) is int and cut.slot in SEALS, "slot")
    r = cut.receipt
    need(
        type(r) is dict
        and r.get("slot") == cut.slot
        and r.get("seal") == SEALS[cut.slot]
        and pin({k: v for k, v in r.items() if k != "seal"}) == r["seal"],
        "seal",
    )
    for key in ("before_writer", "write", "draft", "write_usage", "control", "treatment"):
        data = getattr(cut, key)
        need(type(data) is bytes and digest(data) == r[key + "_sha256"], "component:" + key)
    need(
        r["valid"] is True
        and r["charges"][0]["request_sha256"] == r["write_sha256"]
        and r["charges"][1]["request_sha256"] == r["control_sha256"],
        "receipt",
    )
    system_only(cut.control, cut.treatment)


def tail_wires(st, payload, rows, w, charges, local):
    """Recover requests from recorded dispositions. Never turn indices into votes."""
    flags = [p.issues(r, payload["sources"]) for r in rows]
    same(flags, w["flags"], "static flags")
    cases = [
        dict(index=i, text=r["text"], excerpts={k: payload["sources"][k] for k in r["source_ids"]})
        for i, r in enumerate(rows, 1)
        if not flags[i - 1] and len(rows) <= 10
    ]
    need(cases and p.wire("local", p.ATOM, dict(cases=cases[::-1]), p.LOCAL) == local, "local cases")
    indices = [x["index"] for x in cases]
    kept, final = w["kept"], w["final_indices"]
    need(
        w["status"] == "global_checked" and w["reason"] == "delivered" and w["fallback"] is False,
        "disposition",
    )
    need(
        kept
        and final
        and kept == [i for i in indices if i in kept]
        and final == [i for i in kept if i in final],
        "indices",
    )
    whole = p.wire(
        "whole",
        p.WHOLE,
        dict(question=st.question, answer=[x for x in cases if x["index"] in kept]),
        p.GLOBAL,
    )
    for wire, charge in zip((local, whole), charges[2:], strict=True):
        need(digest(wire) == charge["request_sha256"], "admission wire")
    same([w["candidate"][i - 1] for i in final], w["admitted"], "final indices")
    return whole


def examine(i, config, writer0, cmp0):
    trace, events, rendered = read_slot(i)
    st = before(trace, events, config)
    w = events[-1]
    opt = config["full_writer"]
    need(
        w["attempts"] == 4
        and w["revision"] == opt["revision"] == "preserve_explicit"
        and w["order"] == opt["order"] == "uses_first",
        "writer config",
    )
    charges = []
    for tag, e in zip(TAGS, events[-5:-1], strict=True):
        role = "write" if tag in ("write", "complete") else tag
        u = e["usage"]
        need(
            e["valid"] is True
            and u["model"] == (p.QWEN if role == "write" else p.GPT)
            and 0 < u["completion"] <= p.CAP[role]
            and 0 < u["prompt"] <= 32768 - p.CAP[role],
            "usage",
        )
        charges.append(dict(tag=tag, request_sha256=e["request_sha256"], valid=e["valid"], usage=u))
    payload, aliases, excluded = fw.project(st)
    same(aliases, w["aliases"], "alias order")
    same(excluded, w["excluded_positions"], "projection")
    draft = draft_value(w)
    need(Draft202012Validator(p.schema(payload, "B")).is_valid(draft), "draft schema")
    rows = fw.expand(payload, draft)
    same(bound(rows, aliases), w["first_draft"], "binding")
    plan = rel.offer(st, payload, aliases, w["uses"], rows)
    if plan is not None:
        info = w["relation_completion"]
        same(plan, info["plan"], "relation plan")
        decision = info["decision"]
        revised, details = rel.apply(rows, plan, decision)
        same(details, info, "decision")
        expected = p.wire("write", *rel.request(payload, rows, plan))
    else:
        # The only permitted response keys are sentence1..N. Key order, whitespace
        # and raw transport bytes are NOT recoverable from these bound values.
        decision = {f"sentence{j}": row["text"] for j, row in enumerate(w["candidate"], 1)}
        revised = cmp0.apply(rows, decision)
        expected = p.wire("write", *cmp0.request(st.question, payload["sources"], rows, explicit=True))
    same(bound(revised, aliases), w["candidate"], "complete binding")
    # Re-run 6b5c4c1 control with relation option on even where historical logs
    # did not name that flag. An off-path offer must reproduce the logged wire.
    control_opt = {k: v for k, v in opt.items() if k != "comparison_fidelity"}
    ctrl = capture(writer0, cmp0, st, control_opt, charges, draft, decision, "local")
    need(ctrl["complete"] == expected, "parent completion")
    compat = capture(fw, cmp, st, control_opt, charges, draft, decision, "local")
    need(list(ctrl.items()) == list(compat.items()), "default drift")
    target = capture(
        fw,
        cmp,
        st,
        opt,
        charges,
        draft,
        decision if plan is not None else None,
        "local" if plan is not None else "complete",
    )
    need(target["write"] == ctrl["write"], "first draft request changed")
    if plan is not None:
        need(list(target.items()) == list(ctrl.items()), "binding path changed")
    else:
        system_only(ctrl["complete"], target["complete"])
    whole = tail_wires(st, payload, revised, w, charges, ctrl["local"])
    if plan is not None:
        need(whole == tail_wires(st, payload, revised, w, charges, target["local"]), "binding whole")
    # Compare only historical output. No treatment export or vote is generated.
    final_evidence = list(dict.fromkeys(st.evidence + [s for a in w["admitted"] for s in a["spans"]]))
    if rendered is not None:
        meta = rendered["metadata"]
        saved = State(**{**vars(st), "answer": w["admitted"], "evidence": final_evidence})
        same(export.render(saved, meta["team_id"], meta["submission_id"]), rendered, "embedded export")
    else:
        same(trace["evidence"], final_evidence, "trace evidence")
    raw = compact(st.to_json())
    new = target["complete"]
    rec = receipt_for(i, st, raw, ctrl, draft, charges, new)
    cut = (
        None
        if plan is not None
        else Boundary(
            i, raw, ctrl["write"], compact(draft), compact(charges[0]["usage"]), ctrl["complete"], new, rec
        )
    )
    retained = events if cut is None else events[:-4]
    invalid = [] if cut is None else events[-4:-1]
    info = dict(
        slot=i,
        trace_sha256=rec["trace_sha256"],
        suffix_sha256=rec["suffix_sha256"],
        before_writer_sha256=rec["before_writer_sha256"],
        before_writer_bytes=len(raw),
        prefix_events=len(st.events),
        prefix_request_hashes=sum(bool(e.get("request_sha256")) for e in st.events),
        upstream=rec["upstream"],
        preserved_through_write=rec["preserved"],
        historical_relation_field="relation_completion" in w,
        offer=plan is not None,
        draft_rows=len(rows),
        draft_value_sha256=pin(draft),
        logical_completion_sha256=pin(decision),
        writer_calls=charges,
        treatment_complete_sha256=digest(new),
        complete_wire_delta=len(new) - len(ctrl["complete"]),
        cut_seal=rec["seal"] if cut else None,
        retained=usage(retained),
        obsolete=usage(invalid),
        historical_admitted_sha256=pin(w["admitted"]),
        embedded_export_sha256=pin(rendered) if rendered else None,
        local_whole_reply_recoverable=False,
    )
    return info, cut, retained, invalid


def build():
    for name, h in PINS.items():
        path = ROOT / "medharness" / (name + ".py")
        need(Path(sys.modules["medharness." + name].__file__).resolve() == path, "import location")
        checked(path, h)
    cfg = tomllib.loads(checked(CFG, CFG_SHA).decode())
    writer0, cmp0 = parent("full_writer"), parent("comparison_completion")
    need(cmp0.PRESERVE_EXPLICIT == cmp.PRESERVE_EXPLICIT, "old instruction")
    rows, cuts, retained, invalid = [], [], [], []
    for i in range(1, len(SOURCES) + 1):
        info, cut, keep, drop = examine(i, cfg, writer0, cmp0)
        rows.append(info)
        if cut is not None:
            cuts.append(cut)
        retained.extend(keep)
        invalid.extend(drop)
    report = dict(
        base=BASE,
        treatment=NEW,
        config_sha256=CFG_SHA,
        scope="historical_fixed_prefix_only",
        verified_logical_retention=usage(retained),
        invalidated=usage(invalid),
        changed_slots=[c.slot for c in cuts],
        max_new_calls=3 * len(cuts),
        max_completion_tokens=sum(p.CAP.values()) * len(cuts),
        dispatches=0,
        rows=rows,
    )
    return report, tuple(cuts)


def audit():
    report, cuts = build()
    need([c.slot for c in cuts] == list(SEALS), "cut set")
    for cut in cuts:
        verify_cut(cut)
    return report, cuts


if __name__ == "__main__":
    sys.addaudithook(guard)
    print(compact(audit()[0]).decode())
