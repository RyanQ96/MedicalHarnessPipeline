"""Compare screening decisions on fixed candidates. No answer selection, grading or accuracy estimate."""
import argparse
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import claims, export
from medharness.cli import git_state, load_config
from medharness.llm import LLM
from medharness.pipeline import Harness, State


def checkpoint(raw):
    """Recover only the last reconciliation's unique, registry-adjusted candidates."""
    s = State(**{k: raw[k] for k in State.__dataclass_fields__})
    end = next(i for i in reversed(range(len(s.events)))
               if s.events[i]["stage"] == "compose" and "decisions" in s.events[i])
    start = end
    while start and s.events[start - 1]["stage"] == "check_sentence":
        start -= 1
    attempts = s.events[start:end]
    items = {e["sentence_id"]: e["candidate"] for e in attempts if e["action"] == "original"}
    initial = {e["sentence_id"]: e["verdict"]["status"] for e in attempts if e["action"] == "original"}
    if (not items or initial != s.events[end]["decisions"]
            or len(items) != sum(e["action"] == "original" for e in attempts)):
        raise ValueError(f"Missing or duplicate original checks for {s.qid}")
    # The historical screen stopped at the first support, before merging or ordering.
    last = {e["sentence_id"]: e for e in attempts}
    actions = {"original": "accept", "context": "recite", "narrow": "narrow"}
    previous = {}
    for k, event in last.items():
        supported = event["verdict"]["status"] == "supported"
        previous[k] = dict(initial=initial[k], action=actions[event["action"]] if supported else "omit",
                           result=event["candidate"] if supported else None)
    s.answer = [item for k, item in items.items() if k.startswith("A")]
    s.events = s.events[:start]
    return s, items, previous, attempts


def replay(h, verifier, raw):
    s, items, previous, attempts = checkpoint(raw)
    start = len(s.events)
    checked = claims.check(h, s, items, verifier)
    s.events = s.events[start:]
    decisions = [e for e in s.events if e["stage"] == "claim_decision"]
    actions = {e["sentence_id"]: e["action"] for e in decisions}
    if (len(decisions) != len(items) or actions.keys() != items.keys() or checked.keys() != items.keys()
            or any((actions[k] == "omit") != (checked[k] is None) for k in items)):
        raise ValueError(f"Unpaired decisions for {s.qid}")
    # Use the exporter's verbatim check on every surviving candidate without composing an answer.
    s.answer = [row for row in checked.values() if row is not None]
    cited = {sid for row in [*items.values(), *s.answer] for sid in row["spans"]}
    cited.update(sid for old in previous.values() if old["result"] for sid in old["result"]["spans"])
    cited.update(sid for e in s.events if e["stage"] == "readback" for a in e["articles"] for sid in a["spans"])
    failed = sorted({e.get("sentence_id") or e["stage"] for e in attempts + s.events
                     if e.get("error") or (e.get("verdict") or {}).get("status") == "unavailable"})
    return dict(qid=s.qid, items=items, previous=previous, actions=actions, checked=checked,
                spans={sid: s.spans[sid] for sid in sorted(cited)}, events=s.events,
                previous_cost=State(s.qid, s.question, events=attempts).cost(), cost=s.cost(),
                verbatim_issues=export.verbatim_issues(s), failures=failed)


def summarize(rows):
    pairs = [(r["previous"][k], action, r["checked"][k]) for r in rows for k, action in r["actions"].items()]
    readbacks = [e for r in rows for e in r["events"] if e["stage"] == "readback"]
    papers = [a for e in readbacks for a in e["articles"]]
    after_readback = Counter(r["actions"][e["sentence_id"]] for r in rows for e in r["events"]
                             if e["stage"] == "readback")

    def counts(actions):
        c = Counter(actions)
        return dict(accepted=c["accept"], changed=c["recite"] + c["narrow"], omitted=c["omit"],
                    recited=c["recite"], narrowed=c["narrow"])

    def totals(field):
        return {k: round(sum(r[field][k] for r in rows), 2) for k in rows[0][field]}

    return dict(
        questions=len(rows), candidates=len(pairs),
        previous=counts(p["action"] for p, _, _ in pairs), replay=counts(a for _, a, _ in pairs),
        transitions=Counter(f"{p['action']}->{a}" for p, a, _ in pairs),
        outputs_changed=sum(p["result"] != result for p, _, result in pairs),
        readback=dict(checks=len(readbacks), actions=after_readback, paper_lookups=len(papers),
                      scopes=Counter(a["scope"] for a in papers),
                      reasons=Counter(a["reason"] for a in papers if a["reason"]),
                      snippets=sum(len(a["spans"]) for a in papers),
                      snippet_truncated=sum(a["snippet_truncated"] for a in papers)),
        previous_cost=totals("previous_cost"), cost=totals("cost"),
        failures={r["qid"]: r["failures"] for r in rows if r["failures"]},
        verbatim_issues={r["qid"]: r["verbatim_issues"] for r in rows if r["verbatim_issues"]},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=Path("data/w4/v12"))
    parser.add_argument("--config", default="configs/w6_claims.toml")
    parser.add_argument("--out", type=Path, default=Path("data/w6/replay"))
    parser.add_argument("--qids", nargs="+")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent questions")
    args = parser.parse_args()
    files = {p.stem: p for p in sorted((args.base / "traces").glob("*.json"))}
    qids = args.qids or list(files)
    if not qids or len(set(qids)) != len(qids) or set(qids) - files.keys():
        parser.error("Empty trace set or duplicate or absent question IDs")
    cfg = load_config(args.config)
    h = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    verifier = LLM(**cfg["verifier"])
    traces = args.out / "traces"
    traces.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()

    def one(qid):
        raw = json.loads(files[qid].read_text())
        if raw["qid"] != qid:
            raise ValueError(f"Trace ID mismatch for {qid}")
        row = replay(h, verifier, raw)
        (traces / files[qid].name).write_text(json.dumps(row, ensure_ascii=False))
        print(qid, dict(Counter(row["actions"].values())), flush=True)
        return row

    with ThreadPoolExecutor(args.workers) as pool:
        summary = summarize(list(pool.map(one, qids)))
    summary.update(base=str(args.base), config=args.config, qids=qids, git=git_state(),
                   claim_verification=cfg["claim_verification"], verifier=cfg["verifier"]["model"],
                   wall_seconds=round(time.monotonic() - start, 2))
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    if summary["failures"] or summary["verbatim_issues"]:
        raise SystemExit(f"Failed checks. See {args.out} for traces.")


if __name__ == "__main__":
    main()
