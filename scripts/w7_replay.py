"""Paired frozen-input experiments from the last pre-selection W6 checkpoint.

No evaluator imports or reference data. All costs include shared prefix calls,
including those reused across arms. Restart with a fresh output directory.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time

from medharness import adaptive, export, focus
from medharness.allocation import order_for, paper_pool
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness, State


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def checkpoint(t):
    events = t["events"]
    last = max(i for i, e in enumerate(events) if e["stage"] == "select")
    prefix = deepcopy(events[:last])
    short, core = [e for e in prefix if e["stage"] in ("focus_papers", "focus_core")]
    draft, = [e for e in prefix if e["stage"] == "compose"]
    if not draft["answer"] or core["keys"] != events[last]["pool"] or prefix[-1] != core:
        raise ValueError(f"Unexpected pre-selection history for {t['qid']}")
    initial = {k for event in prefix if event["stage"] == "select" for k in event["spans"]}
    initial.update(k for a in draft["answer"] for k in a["spans"])
    # Rebuild the pre-verification state. No final proposal, downstream memory,
    # decisions, answer or final evidence list are copied into the checkpoint.
    s = State(t["qid"], t["question"], plan=deepcopy(t["plan"]), docs=deepcopy(t["docs"]),
              rounds=deepcopy(t["rounds"]), spans={k: t["spans"][k].copy() for k in sorted(initial)},
              answer=deepcopy(draft["answer"]), events=prefix)
    return s, short, core, deepcopy(events[last])


def window_id(s, ids):
    return digest([[i, s.spans[i]["key"], s.spans[i]["text"]] for i in ids])


def extraction(source, s, ids):
    """Share only the pre-Writer extractions, including their original usage."""
    events = source["events"]
    p = max(i for i, e in enumerate(events) if e["stage"] == "select")
    end = next(i for i in range(p+1, len(events)) if events[i]["stage"] == "focus_write")
    if (s.qid, s.question, s.plan, ids) != (source["qid"], source["question"], source["plan"], events[p]["spans"]):
        raise ValueError("Different source window")
    if any(s.spans[i] != source["spans"][i] for i in ids):
        raise ValueError("Different source excerpts")
    extracted = events[p+1:end]
    if not extracted or any(e["stage"] != "result_memory" or e.get("error") for e in extracted):
        raise ValueError("Incomplete cached extraction")
    if {i for e in extracted for i in e["sources"]} != {i for i in ids if s.spans[i]["view"] != "title"}:
        raise ValueError("Memory input mismatch")
    for event in extracted:
        if (any(s.spans[i]["key"] != event["key"] for i in event["sources"])
                or any(r["span"] not in event["sources"] or r["key"] != event["key"] for r in event["results"])):
            raise ValueError("Mismatched result source")
    return deepcopy(extracted)


def generate(h, source, policy, cached=None):
    s, short, core, prior = checkpoint(source)
    prefix = s.cost()
    cfg = h.cfg
    keys = order_for(s, short, core, policy, cfg.get("allocation", {}))
    kind = short["kind"]
    old = s.answer
    retained = focus.read_window(h, s, keys, kind, cfg["focus"])
    ids = list(s.evidence)
    if not ids or s.events[-1]["chars"] > cfg["focus"]["max_chars"]:
        raise ValueError("Invalid Writer window")
    if policy == "A" and (prior["spans"] != ids or prior["chars"] != s.events[-1]["chars"]):
        raise ValueError("Baseline window changed")
    saved = 0
    if cached is not None:
        shared = extraction(cached, s, ids)
        s.events.extend(shared)
        saved = len(shared)
    elif ids == prior["spans"]:
        shared = extraction(source, s, ids)
        s.events.extend(shared)
        saved = len(shared)
    summary = dict(policy=policy, papers=keys, kind=kind, shared_calls=saved, window=window_id(s, ids),
                   chars=s.events[-1-saved]["chars"], pool=digest(short["pool"]), prefix=prefix)
    proposal = focus.compose(h, s, kind, cfg["focus"])
    if not proposal:
        raise ValueError(f"Empty proposal for {s.qid}: {s.events[-1].get('error')}")
    s.evidence = list(dict.fromkeys(ids + retained))
    s.answer = proposal
    h.verify(s)
    adaptive.reconcile(h, s, old, preserve_order=True, limit=cfg["focus"]["max_sentences"])
    return s, summary


def extend(h, t, cfg):
    from medharness.coverage_revision import revise
    s = State(**{k: t[k] for k in State.__dataclass_fields__})
    short, = [e for e in s.events if e["stage"] == "focus_papers"]
    before = deepcopy(s.answer)
    rev = dict(base=digest(before), prefix=s.cost())
    revise(h, s, paper_pool(s, short), cfg)
    if s.answer[:len(before)] != before or s.events[-1]["stage"] != "coverage_revision":
        raise ValueError("Changed previously verified answer")
    return s, rev


def write_row(s, cfg, out):
    if not s.answer or export.verbatim_issues(s):
        raise ValueError(f"Invalid answer for {s.qid}")
    row = export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
    tr = dict(s.to_json(), cost=s.cost(), verbatim_issues=[])
    (out / "traces" / f"{s.qid}.json").write_text(json.dumps(tr, ensure_ascii=False))
    print(out.name, s.qid, len(s.answer), s.cost()["llm_calls"], flush=True)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, default=Path("data/w6/release/end_to_end"))
    p.add_argument("--config", type=Path, default=Path("configs/w6_claims.toml"))
    p.add_argument("--policy", choices=list("ABCD"), default="D")
    p.add_argument("--view", choices=["legacy", "raw", "table", "graph"], default="legacy")
    p.add_argument("--memory-from", type=Path)
    p.add_argument("--revise", action="store_true")
    p.add_argument("--evidence-first", action="store_true")
    p.add_argument("--matched", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if (args.matched or args.evidence_first) and not args.revise:
        p.error("--matched and --evidence-first require --revise")
    cfg = load_config(args.config)
    base = json.loads((args.base / "manifest.json").read_text())
    if any(base["config"].get(k) != v for k, v in cfg.items()):
        raise ValueError("Frozen configuration mismatch")
    cfg["result_view"] = {"mode": args.view}
    if args.policy == "D":
        cfg["allocation"] = dict(min_papers=4, max_papers=12)
    if args.revise:
        cfg = deepcopy(base["config"])
        cfg["coverage_revision"] = dict(max_sentences=10, extra_sentences=2, max_new=3,
                                         evidence_first=args.evidence_first)
    paths = sorted((args.base / "traces").glob("*.json"))
    if len(paths) != base["n"] or base["errors"]:
        raise ValueError("Incomplete source run")
    destinations = [args.out] + ([args.matched] if args.matched else [])
    for dest in destinations:
        (dest / "traces").mkdir(parents=True, exist_ok=False)
    h = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    start = time.monotonic()

    def one(path):
        raw = path.read_bytes()
        t = json.loads(raw)
        if t["qid"] != path.stem:
            raise ValueError("Source ID mismatch")
        if args.revise:
            s, meta = extend(h, t, cfg["coverage_revision"])
        else:
            cache = json.loads((args.memory_from / "traces" / path.name).read_text()) if args.memory_from else None
            s, meta = generate(h, t, args.policy, cache)
        meta["source_sha256"] = hashlib.sha256(raw).hexdigest()
        rows = [write_row(s, cfg, args.out)]
        if args.matched:
            ev = s.events[-1]
            limit = ev["previous"] + len(ev["matched"])
            s.answer = s.answer[:limit]
            ev.update(answer=s.answer, added=ev["matched"], sentences=len(s.answer), matched_projection=True,
                      budget_omitted=ev["ranked"][len(ev["matched"]):])
            rows.append(write_row(s, cfg, args.matched))
        return rows, meta, dict(qid=s.qid, question=s.question, plan=s.plan)

    with ThreadPoolExecutor(args.workers) as ex:
        results = list(ex.map(one, paths))
    for j, dest in enumerate(destinations):
        rows = [r[j] for r, _, _ in results]
        manifest = dict(config=cfg, n=len(rows), errors=0, git=git_state(), indexes=base["indexes"],
                        base=str(args.base), matched_projection=bool(j), seconds=round(time.monotonic()-start, 2),
                        shared_extraction=str(args.memory_from) if args.memory_from else None,
                        questions={v["qid"]: m for _, m, v in results}, audit=export.audit(rows)["counts"])
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))
        (dest / "errors.jsonl").write_text("")
        for name, data in [("answers", rows), ("plans", [v for _, _, v in results])]:
            (dest / (name + ".jsonl")).write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in data))


if __name__ == "__main__":
    main()
