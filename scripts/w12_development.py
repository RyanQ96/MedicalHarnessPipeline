"""Summarize the post-hoc H replay separately from the locked experiment."""
import argparse
import json
from pathlib import Path

from medharness.evaluate import read_jsonl
from scripts.w8_metrics import check_run
from scripts.w9_report import trace_row
from scripts.w12_report import relation_counts, window_stats


def report(root):
    def load(filename):
        return json.loads((root / filename).read_text())
    gold = read_jsonl(root / "locked/gold.jsonl")
    path = root / "run/H"
    checked = check_run(path, gold, read_jsonl(path / "answers.jsonl"), load("run/H/manifest.json"))
    support, votes = load("dev_support.json"), load("dev_votes.json")["H"]
    readers = [load(f"development/r{k}.json") for k in "ab"]
    results, cards = [], []
    for i, ((q, trace, _), g) in enumerate(zip(checked, gold, strict=True), 1):
        reviews = [r[str(i)] for r in readers]
        labels = [r["label"] for r in reviews]
        if any(k not in ("hit", "wrong", "none") for k in labels) or ("hit" in labels and not g["conflicts"]):
            raise ValueError("Invalid contrast verdict")
        panel, stats = trace_row(trace, g, q, votes, support, "H")
        stats.update(window_stats(trace, g["pmids"]))
        stats.update(relation_counts(bool(g["conflicts"]), *labels))
        win = next(e for e in trace.events if e["stage"] == "scope_selection")
        refs = set(g["pmids"])
        stats.update(gained=len((set(win["papers"]) - set(win["before"])) & refs),
                     lost=len((set(win["before"]) - set(win["papers"])) & refs))
        results.append(dict(qid=g["qid"], H=stats))
        cards.append(dict(id=g["qid"], answer=panel, reviews=reviews))
    output = dict(development=True, source="A replay", totals=summarize_one(results), rows=results)
    print(output["totals"])
    (root / "development/summary.json").write_text(json.dumps(output, indent=2)+"\n")
    (root / "development/answers.json").write_text(json.dumps(cards, ensure_ascii=False, indent=2)+"\n")


def summarize_one(results):
    return {k: sum(r["H"][k] for r in results) for k, v in results[0]["H"].items()
            if isinstance(v, (int, float))}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    report(p.parse_args().root)
