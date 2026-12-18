"""Post-hoc source availability and single-step credit changes, separate from scoring."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from medharness.evaluate import read_jsonl
from scripts.w8_metrics import fact_id


def diagnose(trace, target):
    """Locate one designated source. Other citations and paraphrases can still earn credit."""
    key = target["source_pmid"]
    required = set(target["source_span_ids"])
    if key not in trace["docs"]:
        return "outside admitted pool"
    nodes = [e for e in trace["events"] if e["stage"] == "study_map" and e["key"] == key]
    if not nodes:
        return "outside reread"
    if not required <= set(nodes[0]["sources"]):
        return "missing source lines"
    cited = {sid for row in trace["answer"] for sid in row["spans"]}
    if required <= cited:
        return "lines in final citations"
    checks = [e for e in trace["events"] if e["stage"] in ("study_check", "report_check")
              and e["key"] == key and required <= set(e["candidate"]["spans"])]
    if any(e["accepted"] for e in checks):
        return "checked and accepted"
    if checks:
        return "checked and rejected"
    if any(required <= set(row["result"] + row["context"]) for row in nodes[0]["findings"]):
        return "graph proposal only"
    return "available to reader"


def rows(root):
    gold = read_jsonl(root / "locked/gold.jsonl")
    votes = json.loads((root / "votes.json").read_text())
    for g in gold:
        t = json.loads((root / "run/D/traces" / (g["qid"] + ".json")).read_text())
        for n in g["nuggets"]:
            key = fact_id(g["qid"], n["id"])
            stage = diagnose(t, n)
            yield dict(target=key, reference=n["source_pmid"], reference_status=stage,
                       **{k: int(votes[k][key]["both"]) for k in "ABGD"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    data = list(rows(root))
    with (root / "availability.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
    for hit in (0, 1):
        print("D", hit, Counter(r["reference_status"] for r in data if r["D"] == hit))
    for a, b in ("AD", "AB", "BG", "GD"):
        print(a, b, "gained", [r["target"] for r in data if r[a] < r[b]],
              "lost", [r["target"] for r in data if r[b] < r[a]])


if __name__ == "__main__":
    main()
