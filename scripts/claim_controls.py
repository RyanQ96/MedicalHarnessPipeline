"""Compare cited-only verification and article readback on synthetic claim pairs."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import claims, grounding
from medharness.cli import load_config
from medharness.evaluate import read_jsonl
from medharness.llm import LLM
from medharness.pipeline import Harness, State


def build_state(h, case):
    s = State(qid=case["id"], question="")
    spans = {}
    for i, lines in enumerate(case["papers"], 1):
        key = str(i)
        s.docs[key] = dict(key=key, pmid=key, pmcid=None, title="", abstract=" ".join(lines), passages={})
        article = h.spans_of(s.docs[key])
        if [sp["text"] for sp in article] != lines:
            raise ValueError(f"Sentence split changed for {s.qid}, paper {key}")
        spans.update({f"{key}.{j}": sp for j, sp in enumerate(article, 1)})
    for ref in case["cited"]:
        sp = spans[ref]
        s.spans[sp["id"]] = sp
        s.evidence.append(sp["id"])
    return s


def run_case(h, verifier, case):
    s = build_state(h, case)
    claim = case["claim"]
    excerpts = [s.spans[sid]["text"] for sid in s.evidence]
    baseline, usage = grounding.verify(verifier, claim, excerpts, normalize_age=False)
    items = {"A1": dict(text=claim, spans=list(s.evidence))}
    result = claims.check(h, s, items, verifier)["A1"]
    actions = [e["action"] for e in s.events if e["stage"] == "claim_decision"]
    failed = (baseline["status"] == "unavailable" or len(actions) != 1
              or any(e.get("error") or (e.get("verdict") or {}).get("status") == "unavailable"
                     for e in s.events))
    return dict(id=s.qid, baseline=baseline, baseline_usage=usage, result=result, failed=failed,
                action=actions[0] if len(actions) == 1 else None, events=s.events)


def summarize(rows):
    valid = [r for r in rows if not r["failed"]]
    positives = {r["id"] for r in valid if r["expected"] == "supported"}

    def score(retained):
        return dict(true_retentions=len(retained & positives), false_retentions=len(retained - positives),
                    correct=len(valid) - len(retained ^ positives))

    baseline = {r["id"] for r in valid if r["baseline"]["status"] == "supported"}
    kept = {r["id"] for r in valid if r["result"] and r["result"]["text"] == r["claim"]}
    rewrites = [r["id"] for r in valid if r["result"] and r["id"] not in kept]
    return dict(n=len(rows), evaluated=len(valid), supported=len(positives),
                failures=[r["id"] for r in rows if r["failed"]],
                baseline=score(baseline), claims=score(kept), rewrites=rewrites)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/w6_claims.toml")
    parser.add_argument("--cases", default="eval/claim_scope_controls.jsonl")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=Path("data/claim_controls.json"))
    args = parser.parse_args()
    cfg = load_config(args.config)
    h = Harness.__new__(Harness)
    h.cfg, h.llm, h.pmc = cfg, LLM(**cfg["llm"]), None
    verifier = LLM(**cfg["verifier"])
    cases = read_jsonl(args.cases)
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Empty or duplicate controls")
    labels = [case.pop("expected") for case in cases]
    if set(labels) != {"supported", "not_established"}:
        raise ValueError("Invalid control labels")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = pool.map(lambda c: run_case(h, verifier, c), cases)
        rows = [dict(c, expected=y, **r) for c, y, r in zip(cases, labels, results, strict=True)]
    summary = summarize(rows)
    report = dict(config=args.config, source=args.cases, summary=summary, cases=rows)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))
    if summary["failures"]:
        raise SystemExit(f"Failed controls. See {args.out} for traces.")


if __name__ == "__main__":
    main()
