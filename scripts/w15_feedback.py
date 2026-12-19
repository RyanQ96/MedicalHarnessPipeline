"""Validate private W15 reviewer exports and summarize the targeted pilot offline.

Run python -m scripts.w15_feedback --out data/w15/feedback.json data/w15/returns/*.jsonl
from the repository root. Supply one latest JSONL file per independent reviewer.
"""
import argparse
import json
import os
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from scripts.w15_pilot import CHOICES, SCHEMA, digest, public


FIELDS = {"schema", "packet_id", "case_id", "task", "case_hash", "reviewer_id",
          "label", "flagged", "comment"}
EXCLUDED = ("unsure", "skip", "flagged")


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return obj


def index_cases(key):
    """Verify the complete coordinator key and the public fields bound to each row."""
    if not isinstance(key, dict) or key.get("schema") != SCHEMA:
        raise ValueError("Wrong review key version")
    cases = key.get("cases")
    if not isinstance(cases, list) or not cases or key.get("packet_id") != digest(
            dict(schema=SCHEMA, cases=cases)):
        raise ValueError("Missing cases or stale packet hash")

    by_id = {}
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("Expected a case object")
        cid, task = case.get("case_id"), case.get("task")
        if not isinstance(cid, str) or not re.fullmatch(r"R[0-9]{2}", cid) or cid in by_id:
            raise ValueError("Invalid or duplicate case ID")
        if not isinstance(task, str) or task not in CHOICES or case.get("choices") != CHOICES[task]:
            raise ValueError(f"{cid} has invalid task or choices")
        if not isinstance(case.get("prompt"), dict) or case.get("case_hash") != digest(public(case)):
            raise ValueError(f"{cid} has a missing prompt or stale case hash")
        if not isinstance(case.get("source"), dict):
            raise ValueError(f"{cid} has no private source")
        if task == "preference":
            arms = case["source"].get("arms")
            if (not isinstance(arms, dict) or arms.keys() != {"A", "B"} or arms["A"] == arms["B"]
                    or any(not isinstance(a, str) or not a.strip() or a in ("tie", "both_poor")
                           for a in arms.values())):
                raise ValueError(f"{cid} has invalid A/B assignment")
        comparators = case.get("comparators")
        if not isinstance(comparators, dict) or any(
                not name.strip() or label not in case["choices"] or label in EXCLUDED
                for name, label in comparators.items()):
            raise ValueError(f"{cid} has invalid comparator labels")
        by_id[cid] = case
    return by_id


def check_row(row, packet_id, cases):
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError("Unexpected or missing review fields")
    if row["schema"] != SCHEMA or row["packet_id"] != packet_id:
        raise ValueError("Wrong review version or packet")
    cid = row["case_id"]
    if not isinstance(cid, str) or cid not in cases:
        raise ValueError("Unknown case")
    case = cases[cid]
    if row["task"] != case["task"] or row["case_hash"] != case["case_hash"]:
        raise ValueError("Wrong task or case hash")
    rid = row["reviewer_id"]
    if not isinstance(rid, str) or not re.fullmatch(r"r[0-9a-f]{16}", rid):
        raise ValueError("Invalid anonymous reviewer ID")
    if row["label"] not in case["choices"] or type(row["flagged"]) is not bool:
        raise ValueError("Invalid label or flag")
    # HTML maxlength and JavaScript string length count UTF-16 code units.
    if not isinstance(row["comment"], str) or len(row["comment"].encode("utf-16-le")) > 1000:
        raise ValueError("Invalid comment")


def read_review(path, packet_id, cases):
    reviewer = None
    answers = {}
    with path.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream, 1):
            try:
                row = json.loads(line, object_pairs_hook=unique_object)
                check_row(row, packet_id, cases)
                if reviewer is not None and row["reviewer_id"] != reviewer:
                    raise ValueError("Mixed reviewer IDs")
                reviewer = row["reviewer_id"]
                if row["case_id"] in answers:
                    raise ValueError("Duplicate case")
                answers[row["case_id"]] = "flagged" if row["flagged"] else row["label"]
            except ValueError as exc:
                raise ValueError(f"Line {number}: {exc}") from exc
    if not answers:
        raise ValueError("Empty review export")
    return reviewer, answers


def summarize(cases, ratings, reviewers):
    """Count ratings against each comparator, and unordered pairs within each case."""
    tasks, adjudication = {}, []
    for cid, case in cases.items():
        task = case["task"]
        counts = tasks.setdefault(task, dict(
            cases=0, cases_with_evaluable_ratings=0, pending=0, skip=0, unsure=0, flagged=0,
            evaluable=0, labels=Counter(), reviewer_pairs=dict(agree=0, n=0), comparators={}))
        counts["cases"] += 1
        rows = ratings[cid]
        counts["pending"] += reviewers - len(rows)
        for status in EXCLUDED:
            counts[status] += rows.count(status)
        labels = [label for label in rows if label not in EXCLUDED]
        counts["cases_with_evaluable_ratings"] += bool(labels)
        counts["evaluable"] += len(labels)
        # Decode case-specific A/B assignments before pooling preferences.
        arms = case["source"]["arms"] if task == "preference" else {}
        counts["labels"].update(arms.get(label, label) for label in labels)
        pairs = counts["reviewer_pairs"]
        pairs["n"] += len(labels) * (len(labels) - 1) // 2
        pairs["agree"] += sum(a == b for a, b in combinations(labels, 2))

        reasons = []
        if "flagged" in rows:
            reasons.append("flagged")
        if len(set(labels)) > 1:
            reasons.append("reviewer_disagreement")
        for name, expected in case["comparators"].items():
            comparison = counts["comparators"].setdefault(name, dict(cases=0, agree=0, n=0))
            comparison["cases"] += 1
            comparison["n"] += len(labels)
            comparison["agree"] += labels.count(expected)
            if any(label != expected for label in labels):
                reasons.append(f"disagreement_with_{name}")
        if reasons:
            adjudication.append(dict(case_id=cid, task=task, reasons=reasons,
                                     labels=Counter(labels), comparators=case["comparators"]))
    return dict(reviewers=reviewers, tasks=tasks, adjudication=adjudication)


def report(key_path, paths):
    key = json.loads(key_path.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    cases = index_cases(key)
    ratings, reviewers = defaultdict(list), set()
    for number, path in enumerate(paths, 1):
        try:
            reviewer, answers = read_review(path, key["packet_id"], cases)
            if reviewer in reviewers:
                raise ValueError("Duplicate reviewer ID across files")
        except ValueError as exc:
            raise ValueError(f"Review {number}: {exc}") from exc
        reviewers.add(reviewer)
        for cid, label in answers.items():
            ratings[cid].append(label)
    if not reviewers:
        raise ValueError("Supply at least one review export")
    return dict(schema=SCHEMA, packet_id=key["packet_id"],
                interpretation="Targeted pilot. Descriptive agreement counts only. "
                               "No accuracy, calibration or system ranking can be inferred.",
                **summarize(cases, ratings, len(reviewers)))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key", type=Path, default=Path("data/w15/review-key.json"))
    parser.add_argument("--out", type=Path, help="New private report file. Defaults to stdout.")
    parser.add_argument("reviews", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        result = report(args.key, args.reviews)
        text = json.dumps(result, indent=2, sort_keys=True)
        if args.out:
            with open(args.out, "x", encoding="utf-8",
                      opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
                stream.write(text + "\n")
        else:
            print(text)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
