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
from string import ascii_uppercase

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


def check_votes(gold, votes, arms):
    targets = {fact_id(g["qid"], n["id"]) for g in gold for n in g["nuggets"]}
    if set(votes) != set(arms):
        raise ValueError(f"Expected arms {arms} in votes")
    for arm in arms:
        if len(targets) != 4 * len(gold) or set(votes[arm]) != targets:
            raise ValueError(f"Unexpected target set for {arm}")
        for key, vote in votes[arm].items():
            if (not isinstance(vote, dict) or type(vote.get("first")) is not bool
                    or type(vote.get("second")) is not bool
                    or ("both" in vote and vote["both"] is not (vote["first"] and vote["second"]))):
                raise ValueError(f"Invalid blind vote for {arm}/{key}")


def check_inputs(gold, votes, support, arms=ARMS):
    qids = {g["qid"] for g in gold}
    if len(gold) != 18 or len(qids) != 18 or any(len(g["nuggets"]) != 4 for g in gold):
        raise ValueError("Expected 18 distinct questions with four targets each")
    if Counter(g["stratum"] for g in gold) != dict.fromkeys(BATCHES.values(), 6):
        raise ValueError("Expected six questions per stratum")
    if (Counter(len(g["pmids"]) for g in gold) != {2: 6, 3: 12}
            or any(len(set(g["pmids"])) != len(g["pmids"]) for g in gold)):
        raise ValueError("Expected six two-paper and twelve three-paper questions with distinct references")
    validate(gold)
    check_votes(gold, votes, arms)
    if set(support["inputs"]) != set(arms):
        raise ValueError(f"Expected arms {arms} in sentence audits")
    for arm in arms:
        if set(support["inputs"][arm]) != qids:
            raise ValueError(f"Unexpected support question set for {arm}")
        for codes in support["inputs"][arm].values():
            for code in codes:
                result = support["reviews"].get(code, {}).get("result", {})
                if result.get("support") not in LABELS or type(result.get("overreach")) is not bool:
                    raise ValueError(f"Stale support or invalid sentence review for {arm}")


def read_relations(root, gold, arms=ARMS):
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
        if (not isinstance(mapping, dict) or set(mapping) != set(ascii_uppercase[:len(mapping)])
                or any(not isinstance(group, list) or not group for group in mapping.values())
                or Counter(a for group in mapping.values() for a in group) != Counter(arms)):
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


def summarize(rows, arms=ARMS):
    totals = {}
    for arm in arms:
        totals[arm] = {k: sum(r[arm][k] for r in rows)
                       for k, v in rows[0][arm].items() if isinstance(v, (int, float))}
    return totals


def compile_report(root, *, arms=ARMS, comparisons=PAIRS, panel_details=None, allow_empty=False):
    """The first pair defines the primary comparison, including within strata."""
    gold = read_rows((root / "locked/gold.jsonl").read_bytes(), "gold")
    support = load(root / "support.json")
    votes = load(root / "votes.json")
    check_inputs(gold, votes, support, arms)
    relations = read_relations(root, gold, arms)
    questions = [dict(id=g["qid"], kind=g["stratum"], papers=len(g["pmids"]), question=g["question"],
                      targets=[n["text"] for n in g["nuggets"]], contrast_reason=g["contrast_reason"],
                      conflicts=g["conflicts"], arms={}) for g in gold]
    rows = [dict(qid=q["id"], kind=q["kind"], papers=q["papers"], positive=bool(q["conflicts"]))
            for q in questions]
    readers = {name: {} for name in "ab"}
    for arm in arms:
        path = root / "run" / arm
        checked = check_run(path, gold, read_jsonl(path / "answers.jsonl"), load(path / "manifest.json"), allow_empty=allow_empty)
        for reader, field in zip("ab", ("first", "second")):
            readers[reader][arm] = Counter(hits=sum(v[field] for v in votes[arm].values()))
        for (q, trace, _), g, card, row in zip(checked, gold, questions, rows, strict=True):
            panel, stats = trace_row(trace, g, q, votes[arm], support, arm)
            stats.update(window_stats(trace, g["pmids"]))
            if panel_details:
                panel.update(panel_details(trace, stats))
            reviews = relations[g["qid"]][arm]
            for reader, review in reviews.items():
                readers[reader][arm].update(relation_counts(row["positive"], review["label"]))
            counts = relation_counts(row["positive"], *(r["label"] for r in reviews.values()))
            relation = "hit" if counts["tp"] else "wrong" if counts["fp"] else "none"
            row[arm] = dict(stats, relation=relation, **counts)
            card["arms"][arm] = dict(panel, relation=relation, readers=reviews)

    candidate, baseline = comparisons[0]
    pairs = {f"{b}-{a}": compare(rows, a, b) for b, a in comparisons}
    subsets = {kind: [r for r in rows if r["kind"].endswith(kind)] for kind in (*BATCHES.values(), "open")}
    subsets["two_papers"] = [r for r in rows if r["papers"] == 2]
    subsets["three_papers"] = [r for r in rows if r["papers"] == 3]
    subsets["positive"] = [r for r in rows if r["positive"]]
    subsets["negative"] = [r for r in rows if not r["positive"]]
    strata = {}
    for kind, subset in subsets.items():
        counts = {key: {a: sum(r[a][key] for r in subset) for a in arms} for key in ("hits", "tp", "fp", "fn")}
        strata[kind] = dict(n=len(subset), difference=compare(subset, baseline, candidate), **counts)
    dashboard = dict(questions=questions, prompts=templates(), primary=pairs[f"{candidate}-{baseline}"], notes=[])
    return dashboard, dict(totals=summarize(rows, arms), readers=readers, pairs=pairs, strata=strata, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    write_report(root, "w12.json", ARMS, *compile_report(root))


def write_report(root, filename, arms, dashboard, metrics):
    (root / filename).write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
    (root / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    with (root / "paired.csv").open("w", newline="") as f:
        fields = ["qid", "stratum", "papers", "positive", "arm", *metrics["rows"][0]["A"]]
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in metrics["rows"]:
            for arm in arms:
                writer.writerow(dict(row[arm], qid=row["qid"], stratum=row["kind"], papers=row["papers"],
                                     positive=int(row["positive"]), arm=arm, credited=" ".join(row[arm]["credited"])))
    print(json.dumps({k: v for k, v in metrics.items() if k != "rows"}))


if __name__ == "__main__":
    main()
