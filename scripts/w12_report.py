"""Compile W12 with python -m scripts.w12_report data/w12.

summary.json contains rows, numeric totals by arm, reader totals (a and b),
paired target comparisons and strata. paired.csv has one row per question
and arm, including credited targets, calls, old_ref and window_ref, and
the mixed-evidence relation with tp/fp/fn. w12.json adds contrast_reason
and conflicts to each dashboard question, plus relation and both readers'
label and why to each arm. Relation judgments never change target credit.
"""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from medharness.evaluate import read_jsonl
from scripts.w7_eval import LABELS
from scripts.w8_metrics import check_run, fact_id
from scripts.w9_report import compare, templates, trace_row
from scripts.w9_seal import nonempty, rows as read_rows, unique_keys
from scripts.w10_report import selection_stats
from scripts.w12_seal import BATCHES, validate

ARMS = "ARFTG"
PAIRS = ("GA", "GF", "GT", "FR", "RA", "FA", "TA")


def load(path):
    return json.loads(path.read_text(), object_pairs_hook=unique_keys)


def check_inputs(gold, votes, support):
    qids = {g["qid"] for g in gold}
    if len(gold) != 18 or len(qids) != 18 or any(len(g["nuggets"]) != 4 for g in gold):
        raise ValueError("Expected 18 distinct questions with four targets each")
    if Counter(g["stratum"] for g in gold) != dict.fromkeys(BATCHES.values(), 6):
        raise ValueError("Expected six questions per W12 stratum")
    if (Counter(len(g["pmids"]) for g in gold) != {2: 6, 3: 12}
            or any(len(set(g["pmids"])) != len(g["pmids"]) for g in gold)):
        raise ValueError("Expected six two-paper and twelve three-paper questions with distinct references")
    validate(gold)
    targets = {fact_id(g["qid"], n["id"]) for g in gold for n in g["nuggets"]}
    if set(votes) != set(ARMS) or set(support["inputs"]) != set(ARMS):
        raise ValueError("Expected W12 arms ARFTG in votes and sentence audits")
    for arm in ARMS:
        if len(targets) != 72 or set(votes[arm]) != targets:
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


def read_relations(root, gold):
    """Expand each blinded alias to all arms sharing that answer."""
    key = load(root / "key.json")
    if set(key) != {str(i) for i in range(1, len(gold) + 1)}:
        raise ValueError("Incomplete or unexpected answer key")
    reviews = {}
    for reader in "ab":
        merged = reviews[reader] = {}
        for batch in range(1, 4):
            part = load(root / "relations" / f"{reader}{batch}.json")
            if not isinstance(part, dict) or merged.keys() & part.keys():
                raise ValueError(f"Invalid or duplicate relation batch for {reader}")
            merged.update(part)
        if merged.keys() != key.keys():
            raise ValueError(f"Incomplete or unexpected relation questions for {reader}")

    result = {}
    for i, g in enumerate(gold, 1):
        index = str(i)
        mapping = key[index]
        if (not isinstance(mapping, dict) or set(mapping) != set("ABCDE"[:len(mapping)])
                or any(not isinstance(group, list) or not group for group in mapping.values())
                or Counter(a for group in mapping.values() for a in group) != Counter(ARMS)):
            raise ValueError(f"Invalid answer key for question {i}")
        by_arm = result[g["qid"]] = {}
        for reader, entries in reviews.items():
            if not isinstance(entries[index], dict) or entries[index].keys() != mapping.keys():
                raise ValueError(f"Unexpected relation aliases for {reader}/{i}")
            for alias, review in entries[index].items():
                if (not isinstance(review, dict) or review.get("label") not in ("hit", "wrong", "none")
                        or not nonempty(review.get("why"))
                        or (review["label"] == "hit" and not g["conflicts"])):
                    raise ValueError(f"Invalid relation review for {reader}/{i}/{alias}")
                for arm in mapping[alias]:
                    by_arm.setdefault(arm, {})[reader] = review
    return result


def relation_counts(positive, *labels):
    """Any explicit claim without unanimous credit is an FP, even on a positive."""
    tp = int(all(label == "hit" for label in labels))
    fp = int(not tp and any(label != "none" for label in labels))
    return dict(tp=tp, fp=fp, fn=int(positive) - tp)


def window_stats(trace, pmids):
    stats = selection_stats(trace.events, pmids)
    window = next((e["papers"] for e in reversed(trace.events) if e["stage"] == "scope_selection"), None)
    calls = sum(bool(e.get("usage")) for e in trace.events)
    if trace.cost.get("llm_calls", calls) != calls:
        raise ValueError("Inconsistent generation call count")
    old = stats["reread_ref"]
    stats.update(calls=calls, old_ref=old, window_ref=old if window is None else len(set(pmids) & set(window)))
    return stats


def summarize(rows):
    totals = {}
    for arm in ARMS:
        totals[arm] = {k: sum(r[arm][k] for r in rows)
                       for k, v in rows[0][arm].items() if isinstance(v, (int, float))}
    return totals


def compile_report(root):
    gold = read_rows((root / "locked/gold.jsonl").read_bytes(), "gold")
    support = load(root / "support.json")
    votes = load(root / "votes.json")
    check_inputs(gold, votes, support)
    relations = read_relations(root, gold)
    questions = [dict(id=g["qid"], kind=g["stratum"], papers=len(g["pmids"]), question=g["question"],
                      targets=[n["text"] for n in g["nuggets"]], contrast_reason=g["contrast_reason"],
                      conflicts=g["conflicts"], arms={}) for g in gold]
    rows = [dict(qid=q["id"], kind=q["kind"], papers=q["papers"], positive=bool(q["conflicts"]))
            for q in questions]
    readers = {name: {} for name in "ab"}
    for arm in ARMS:
        path = root / "run" / arm
        checked = check_run(path, gold, read_jsonl(path / "answers.jsonl"), load(path / "manifest.json"))
        for reader, field in zip("ab", ("first", "second")):
            readers[reader][arm] = Counter(hits=sum(v[field] for v in votes[arm].values()))
        for (q, trace, _), g, card, row in zip(checked, gold, questions, rows, strict=True):
            panel, stats = trace_row(trace, g, q, votes[arm], support, arm)
            stats.update(window_stats(trace, g["pmids"]))
            reviews = relations[g["qid"]][arm]
            for reader, review in reviews.items():
                readers[reader][arm].update(relation_counts(row["positive"], review["label"]))
            counts = relation_counts(row["positive"], *(r["label"] for r in reviews.values()))
            relation = "hit" if counts["tp"] else "wrong" if counts["fp"] else "none"
            row[arm] = dict(stats, relation=relation, **counts)
            card["arms"][arm] = dict(panel, relation=relation, readers=reviews)

    pairs = {f"{b}-{a}": compare(rows, a, b) for b, a in PAIRS}
    subsets = {kind: [r for r in rows if r["kind"].endswith(kind)] for kind in (*BATCHES.values(), "open")}
    subsets["two_papers"] = [r for r in rows if r["papers"] == 2]
    subsets["three_papers"] = [r for r in rows if r["papers"] == 3]
    subsets["positive"] = [r for r in rows if r["positive"]]
    subsets["negative"] = [r for r in rows if not r["positive"]]
    strata = {}
    for kind, subset in subsets.items():
        counts = {key: {a: sum(r[a][key] for r in subset) for a in ARMS} for key in ("hits", "tp", "fp", "fn")}
        strata[kind] = dict(n=len(subset), difference=compare(subset, "A", "G"), **counts)
    dashboard = dict(questions=questions, prompts=templates(), primary=pairs["G-A"], notes=[])
    return dashboard, dict(totals=summarize(rows), readers=readers, pairs=pairs, strata=strata, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    dashboard, metrics = compile_report(root)
    (root / "w12.json").write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
    (root / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    with (root / "paired.csv").open("w", newline="") as f:
        fields = ["qid", "stratum", "papers", "positive", "arm", *metrics["rows"][0]["A"]]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in metrics["rows"]:
            for arm in ARMS:
                writer.writerow(dict(row[arm], qid=row["qid"], stratum=row["kind"], papers=row["papers"],
                                     positive=int(row["positive"]), arm=arm, credited=" ".join(row[arm]["credited"])))
    print(json.dumps({k: v for k, v in metrics.items() if k != "rows"}))


if __name__ == "__main__":
    main()
