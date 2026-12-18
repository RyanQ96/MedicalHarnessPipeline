"""Compile paired W11 runs, sentence audits and fixed blind votes for the dashboard."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from medharness.evaluate import read_jsonl
from scripts.w7_eval import LABELS
from scripts.w8_metrics import check_run, fact_id
from scripts.w9_report import compare, templates, trace_row
from scripts.w9_seal import unique_keys
from scripts.w10_report import selection_stats

ARMS = "ABGD"
STRATA = ("clinical_named", "clinical_open", "basic_open")


def check_inputs(gold, votes, support):
    qids = {g["qid"] for g in gold}
    if len(gold) != 24 or len(qids) != 24 or any(len(g["nuggets"]) != 4 for g in gold):
        raise ValueError("Expected 24 distinct questions with four targets each")
    if Counter(g["stratum"] for g in gold) != dict.fromkeys(STRATA, 8):
        raise ValueError("Expected eight questions per W11 stratum")
    if (Counter(len(g["pmids"]) for g in gold) != {2: 18, 3: 6}
            or any(len(set(g["pmids"])) != len(g["pmids"]) for g in gold)):
        raise ValueError("Expected 18 two-paper and six three-paper questions with distinct references")

    targets = {fact_id(g["qid"], n["id"]) for g in gold for n in g["nuggets"]}
    if set(votes) != set(ARMS) or set(support["inputs"]) != set(ARMS):
        raise ValueError("Expected W11 arms ABGD in votes and sentence audits")
    for arm in ARMS:
        if len(targets) != 96 or set(votes[arm]) != targets:
            raise ValueError(f"Unexpected target set for {arm}")
        for key, vote in votes[arm].items():
            if (not isinstance(vote, dict) or type(vote.get("first")) is not bool
                    or type(vote.get("second")) is not bool
                    or ("both" in vote and vote["both"] is not (vote["first"] and vote["second"]))):
                raise ValueError(f"Invalid blind vote for {arm}/{key}")
        if set(support["inputs"][arm]) != qids:
            raise ValueError(f"Unexpected support question set for {arm}")
        for codes in support["inputs"][arm].values():
            for code in codes:
                result = support["reviews"].get(code, {}).get("result", {})
                if result.get("support") not in LABELS or type(result.get("overreach")) is not bool:
                    raise ValueError(f"Stale support or invalid sentence review for {arm}")


def study_stats(events, pmids):
    """Measure the window union and verification outcomes independently of target credit."""
    stats = selection_stats(events, pmids)
    reread, added = set(), set()
    mapped = 0
    proposals, accepted = Counter(), Counter()
    for event in events:
        stage = event["stage"]
        if stage == "report_merge":
            reread = set(event["papers"])
        elif stage == "study_expand":
            added.update(event["added"])
        elif stage == "study_map":
            mapped += 1
        elif stage == "study_check":
            if type(event.get("repair")) is not bool or type(event.get("accepted")) is not bool:
                raise ValueError("Invalid study_check outcome")
            kind = "repair" if event["repair"] else "original"
            proposals[kind] += 1
            accepted[kind] += event["accepted"]
    added -= reread
    union = reread | added
    refs = set(pmids)
    stats.update(added=len(added), added_ref=len(added & refs), union=len(union),
                 union_ref=len(union & refs), mapped=mapped, proposed=proposals.total(),
                 accepted=accepted.total(), original_proposed=proposals["original"],
                 original_accepted=accepted["original"], repair_proposed=proposals["repair"],
                 repair_accepted=accepted["repair"])
    return stats


def compile_report(root):
    gold = read_jsonl(root / "locked/gold.jsonl")
    support = json.loads((root / "support.json").read_text(), object_pairs_hook=unique_keys)
    votes = json.loads((root / "votes.json").read_text(), object_pairs_hook=unique_keys)
    check_inputs(gold, votes, support)
    questions = [dict(id=g["qid"], kind=g["stratum"], papers=len(g["pmids"]), question=g["question"],
                      targets=[n["text"] for n in g["nuggets"]], arms={}) for g in gold]
    rows = [dict(qid=q["id"], kind=q["kind"], papers=q["papers"]) for q in questions]
    totals = {}
    for arm in ARMS:
        path = root / "run" / arm
        checked = check_run(path, gold, read_jsonl(path / "answers.jsonl"),
                            json.loads((path / "manifest.json").read_text()))
        for (q, trace, _), g, card, row in zip(checked, gold, questions, rows, strict=True):
            card["arms"][arm], row[arm] = trace_row(trace, g, q, votes[arm], support, arm)
            row[arm].update(study_stats(trace.events, g["pmids"]))
        totals[arm] = {k: sum(r[arm][k] for r in rows) for k in rows[0][arm] if k != "credited"}

    pairs = {f"{b}-{a}": compare(rows, a, b) for a, b in ("AD", "AB", "BG", "GD", "BD")}
    subsets = {kind: [r for r in rows if r["kind"].endswith(kind)] for kind in (*STRATA, "open")}
    subsets["two_papers"] = [r for r in rows if r["papers"] == 2]
    subsets["three_papers"] = [r for r in rows if r["papers"] == 3]
    strata = {}
    for kind, subset in subsets.items():
        strata[kind] = dict(n=len(subset), hits={k: sum(r[k]["hits"] for r in subset) for k in ARMS},
                            difference=compare(subset, "A", "D"))
    dashboard = dict(questions=questions, prompts=templates(), primary=pairs["D-A"], notes=[])
    return dashboard, dict(totals=totals, pairs=pairs, strata=strata, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    dashboard, metrics = compile_report(root)
    (root / "w11.json").write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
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
