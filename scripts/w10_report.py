"""Compile four paired W10 runs, sentence reviews and blind votes for the dashboard."""
import argparse
import csv
import json
from pathlib import Path

from medharness.evaluate import read_jsonl
from scripts.w8_metrics import check_run, fact_id
from scripts.w9_report import compare, templates, trace_row


ARMS = "AWBD"


def selection_stats(events, pmids):
    """Keep the original focus window separate from any subsequent reread."""
    focus, reread, promoted = set(), set(), set()
    awaiting_focus = False
    for event in events:
        stage = event["stage"]
        if stage == "focus_papers":
            awaiting_focus = True
        elif stage == "select" and awaiting_focus:
            focus = set(event["pool"])
            awaiting_focus = False
        elif stage == "report_merge":
            reread = set(event["papers"])
        elif stage == "relevance_selection":
            promoted = set(event["promotions"])
    refs = set(pmids)
    return dict(read=len(refs & focus), reread=len(reread), reread_ref=len(refs & reread),
                relevance_promotions=len(promoted), relevance_promoted_ref=len(refs & promoted))


def compile_report(root):
    gold = read_jsonl(root / "locked/gold.jsonl")
    if len(gold) != 12 or any(len(g["nuggets"]) != 4 for g in gold):
        raise ValueError("Expected 12 questions with four targets each")
    support = json.loads((root / "support.json").read_text())
    votes = json.loads((root / "votes.json").read_text())
    targets = {fact_id(g["qid"], n["id"]) for g in gold for n in g["nuggets"]}
    questions = [dict(id=g["qid"], kind=g["stratum"], question=g["question"],
                      targets=[n["text"] for n in g["nuggets"]], arms={}) for g in gold]
    rows = [dict(qid=g["qid"], kind=g["stratum"]) for g in gold]
    totals = {}
    for arm in ARMS:
        if set(votes[arm]) != targets:
            raise ValueError(f"Unexpected target set for {arm}")
        path = root / "run" / arm
        checked = check_run(path, gold, read_jsonl(path / "answers.jsonl"),
                            json.loads((path / "manifest.json").read_text()))
        for (q, trace, _), g, card, row in zip(checked, gold, questions, rows, strict=True):
            card["arms"][arm], row[arm] = trace_row(trace, g, q, votes[arm], support, arm)
            row[arm].update(selection_stats(trace.events, g["pmids"]))
        totals[arm] = {k: sum(r[arm][k] for r in rows) for k in rows[0][arm] if k != "credited"}

    pairs = {f"{b}-{a}": compare(rows, a, b) for a, b in ("AD", "AB", "AW", "WD", "BD")}
    strata = {}
    for kind in ("clinical_named", "clinical_open", "basic_open", "open"):
        subset = [r for r in rows if r["kind"].endswith(kind)]
        if not subset:
            continue
        strata[kind] = dict(n=len(subset), hits={k: sum(r[k]["hits"] for r in subset) for k in ARMS},
                            difference=compare(subset, "A", "D"))
    dashboard = dict(questions=questions, prompts=templates(), primary=pairs["D-A"], notes=[])
    return dashboard, dict(totals=totals, pairs=pairs, strata=strata, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    dashboard, metrics = compile_report(root)
    (root / "w10.json").write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
    (root / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    with (root / "paired.csv").open("w", newline="") as f:
        fields = ["qid", "stratum", "arm", *metrics["rows"][0]["A"]]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in metrics["rows"]:
            for arm in ARMS:
                writer.writerow(dict(row[arm], qid=row["qid"], stratum=row["kind"], arm=arm,
                                     credited=" ".join(row[arm]["credited"])))
    print(json.dumps({k: v for k, v in metrics.items() if k != "rows"}))


if __name__ == "__main__":
    main()
