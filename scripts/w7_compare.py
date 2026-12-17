"""Compare three candidate coverage signals on the repeated W7 selection/view trials.

No model calls. Inputs are from w7_blind score, w7_semantic and w7_matcher.
The comparator is agreement between two blind model reads, not clinical truth.
"""
import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from medharness.evaluate import digest
from scripts.w7_eval import fact_id, frozen_targets

ARMS = (("A", "B", "C", "D"), ("raw", "table", "graph"))
REPEATS = ("", "r2", "r3")
JUDGES = ("v2", "semantic", "matcher")


def counts(rows, verified):
    """Agreement by target and by paired run. Always report the tied comparisons."""
    result = {}
    for judge in JUDGES:
        c = Counter(dict(tp=0, fp=0, fn=0, tn=0, abstain=0, same=0, opposite=0, tied=0, blind_tie=0))
        for row in rows.values():
            usable = set(row["ids"]) - row["disputed"]
            ref = row["both"]
            proposed = row[judge] & usable
            c.update(tp=len(ref & proposed), fp=len(proposed-ref), fn=len(ref-proposed),
                     tn=len(usable-ref-proposed), abstain=len(row["disputed"]))
        for group in ARMS:
            for suffix in REPEATS:
                for left, right in combinations(group, 2):
                    a, b = rows[left + suffix], rows[right + suffix]
                    ref = len(a["both"] & verified) - len(b["both"] & verified)
                    gap = len(a[judge] & verified) - len(b[judge] & verified)
                    c["blind_tie" if not ref else "tied" if not gap else "same" if gap*ref > 0 else "opposite"] += 1
        result[judge] = dict(c)
    return result


def compare(root, paths):
    gold, verified = frozen_targets()
    ids = {fact_id(g["qid"], n["id"]) for g in gold for n in g["nuggets"]}
    votes = {}
    for path in paths:
        batch = json.loads(path.read_text())
        if votes.keys() & batch.keys():
            raise ValueError("Duplicate trial")
        votes.update(batch)
    rows = {}
    for group in ARMS:
        for arm in group:
            for suffix in REPEATS:
                name = arm + suffix
                review = votes[name]
                if set(review) != ids or any(
                        any(type(v[k]) is not bool for k in ("first", "second", "both", "verified"))
                        or v["both"] != (v["first"] and v["second"]) or v["verified"] != (i in verified)
                        for i, v in review.items()):
                    raise ValueError(f"Malformed review for {name}")
                quality = json.loads((root / (name + ".json")).read_text())
                row = dict(ids=ids, both={i for i, v in review.items() if v["both"]},
                           disputed={i for i, v in review.items() if v["first"] != v["second"]},
                           v2=set(quality["totals"]["coverage"]["all"]["hits"]))
                for folder in ("semantic", "matcher"):
                    sem = json.loads((root / folder / (name + ".json")).read_text())
                    if sem["report_hash"] != digest(quality) or sem["inputs"] != quality["protocol"]:
                        raise ValueError(f"Mismatched input for {folder}/{name}")
                    row[folder] = set(sem["coverage"]["all"]["hits"])
                if any(not row[j] <= ids for j in JUDGES):
                    raise ValueError("Unknown target")
                rows[name] = row
    return dict(judges=counts(rows, verified),
                per_run={name: {k: len(row[k] & verified) for k in ("both", *JUDGES)} for name, row in rows.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("reviews", type=Path, nargs="+")
    args = p.parse_args()
    print(json.dumps(compare(args.root, args.reviews), indent=2))
