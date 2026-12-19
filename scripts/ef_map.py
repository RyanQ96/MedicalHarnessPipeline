"""Audit saved pre-selection evidence. Counts refer to trace events and IDs only.

python -m scripts.ef_map --run data/ef/run --out data/ef/maps --arms A B C
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from medharness.evidence_map import build


def counts(view):
    accepted = [c for c in view["checks"] if c["accepted"]]
    eligible = [c for c in view["candidates"].values() if c["eligible"]]
    # A draft can be deduplicated with a late candidate. D-only provenance
    # describes the recorded checks, never the value of deleting that draft.
    draft = {cid for cid, c in view["candidates"].items() if not c["report_checks"] and c["claim_decisions"]
             and all(r["id"].startswith("D") for r in c["claim_decisions"])}
    return dict(questions=1, scope_pools=int("scope_pool" in view["stages"]),
                reported_parts=len(view["parts"]),
                unresolved_parts=sum(not p["nominated"] for p in view["parts"]),
                sole_nomination=sum(len(p["nominated"]) == 1 for p in view["parts"]),
                parts_only_d_checks=sum(bool(p["nominated"]) and set(p["nominated"]) <= draft
                                        for p in view["parts"]),
                eligible=len(eligible),
                eligible_report_checked=sum(bool(c["report_checks"]) for c in eligible),
                eligible_claim_only=sum(bool(c["claim_decisions"]) and not c["report_checks"] for c in eligible),
                quotes=sum(len(p["quotes"]) for p in view["reports"].values()),
                proposed_links=len(view["question_links"]), accepted_checks=len(accepted),
                accepted_with_uncited_roles=sum(bool(c["uncited_roles"]) for c in accepted))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--arms", nargs="+", default=["A", "B", "C"])
    args = parser.parse_args()
    summary, questions = {}, {}
    for arm in args.arms:
        folder = args.run / arm / "traces"
        files = sorted(folder.glob("*.json"))
        if not files or (questions and set(questions) != {f.stem for f in files}):
            raise ValueError(f"Empty or unmatched set at {folder}")
        dest = args.out / arm
        dest.mkdir(parents=True, exist_ok=False)
        totals = Counter()
        rows = {}
        for file in files:
            view = build(json.loads(file.read_bytes()))
            if file.stem != view["qid"] or questions.setdefault(file.stem, view["question"]) != view["question"]:
                raise ValueError(f"Mismatched question at {file}")
            rows[file.stem] = counts(view)
            totals.update(rows[file.stem])
            (dest / file.name).write_text(json.dumps(view, ensure_ascii=False, indent=2) + "\n")
        summary[arm] = dict(totals=totals, rows=rows)
        print(arm, dict(totals))
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
