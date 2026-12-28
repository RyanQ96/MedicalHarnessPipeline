"""Exploratory post-read diagnostics. No relabeling, regrading or access to prior runs.

Only compare the structure declared in the two readings of each new synthetic
case. Preserve original order within each unit vector, ignore order within
each set of proving IDs, and ignore quote boundaries and notes.
"""

from collections import Counter
import argparse
from pathlib import Path

from spark2.e1 import RULES, encode, read, read_votes, require, sha, decode
from scripts.e1_study import HERE, cases, collect, render, freeze


def structure(row):
    return {
        "P": [sorted(group) for group in row["P"]],
        "R": {f: sorted(sorted(g) for g in groups) for f, groups in row["R"].items()},
        "E": [sorted(witnesses) for witnesses in row["E"]],
        "C": row["C"],
        "X": sorted(row["X"]),
    }


def compare(records):
    agreements = Counter()
    for name in cases():
        for v in (0, 1):
            a, b = (records[name, v, r] for r in (0, 1))
            agreements["variants"] += 1
            agreements["identical"] += a == b
            for k in "PRECX":
                agreements[k] += a[k] == b[k]
            for f, proofs in a["R"].items():
                agreements["targets"] += 1
                agreements["same_groups"] += proofs == b["R"][f]
            for row in (a, b):
                for groups in row["R"].values():
                    if not groups:
                        agreements["missing"] += 1
                    elif len(groups) > 1:
                        agreements["alternatives"] += 1
                    elif len(groups[0]) > 1:
                        agreements["joint"] += 1
                    else:
                        agreements["single"] += 1
                agreements["multi_source_claims"] += sum(len(x) > 1 for x in row["E"])
    return dict(agreements)


def analyze(folder):
    packets = render()
    require(freeze(packets) == decode(read(HERE / "freeze.json")), "input drift")
    _, receipts = collect(folder, packets)
    aggregate = read(HERE / "aggregate.json")
    require(decode(aggregate)["receipts"] == receipts, "votes differ from original")
    records = {k: {} for k in RULES}
    for tag, (packet, keys, rule) in packets.items():
        _, _, rows = read_votes(packet, read(folder / (tag + ".jsonl")))
        for row in rows:
            records[rule][keys[row["id"]]] = structure(row)
    return dict(
        aggregate_sha256=sha(aggregate),
        counts={rule: compare(rows) for rule, rows in records.items()},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(encode(analyze(parser.parse_args().folder)))
