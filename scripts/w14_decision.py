"""Apply the prespecified gates to the W14 paired table. No composite score."""
import argparse
import json
from pathlib import Path

from scripts.w9_report import compare


def failures(new, base):
    checks = {
        "fact gain": new["hits"] > base["hits"],
        "conflict F1": new["f1"] >= base["f1"],
        "full support": (new["support_rate"] is not None and base["support_rate"] is not None
                         and new["support_rate"] >= base["support_rate"]),
        "false alarms": new["false_alarms"] <= base["false_alarms"],
        "abstentions": new["empty"] <= base["empty"],
        "token budget": 5 * new["tokens"] <= 6 * base["tokens"],
    }
    return [label for label, passed in checks.items() if not passed]


def decision(summary, audit):
    totals, rows = summary["totals"], summary["rows"]
    if set(audit["questions"]) != {r["qid"] for r in rows}:
        raise ValueError("Audit and score IDs differ")
    checks = {a: failures(t, totals["A"]) for a, t in totals.items() if a != "A"}
    pairs = {}
    for pair, data in summary["pairs"].items():
        new, base = pair.split("-")
        if compare(rows, base, new)["net"] != data["net"]:
            raise ValueError("Inconsistent pair scores")
        by_question = {}
        for row in rows:
            old = set(row[base]["credited"])
            current = set(row[new]["credited"])
            if old != current or row[new]["relation"] != row[base]["relation"]:
                by_question[row["qid"]] = dict(gained=sorted(current-old), lost=sorted(old-current),
                                               before=row[base]["relation"], after=row[new]["relation"])
        pairs[pair] = by_question

    # Descriptive sensitivity checks. Conditioning on realized changes cannot identify causal effects.
    subsets = {}
    for field in ("any_span_change", "any_hints", "incomplete"):
        key = "C2" if field == "incomplete" else "E2"
        for observed in (False, True):
            subset = [r for r in rows if bool(audit["questions"][r["qid"]][key][field]) == observed]
            if subset:
                subsets[f"{key}.{field}={observed}"] = dict(
                    questions=len(subset), hits={a: sum(r[a]["hits"] for r in subset) for a in totals})
    return dict(failed_checks=checks, eligible=[a for a in checks if not checks[a]],
                changes=pairs, descriptive_subsets=subsets)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    root = p.parse_args().root
    report = decision(*[json.loads((root / f"{name}.json").read_text()) for name in ("summary", "audit")])
    (root / "decision.json").write_text(json.dumps(report, indent=2))
    print("Gates", report["failed_checks"])
