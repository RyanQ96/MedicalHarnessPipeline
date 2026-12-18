"""Prepare second-stage anonymous reviews only after both sets of fact votes."""
from pathlib import Path
import argparse
import json
from medharness.evaluate import read_jsonl
from scripts.w12_run import ARMS
from scripts.w8_blind import build


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    root = args.root
    gold = read_jsonl(root / "locked/gold.jsonl")
    votes = json.loads((root / "votes.json").read_text())
    if set(votes) != set(ARMS) or any(len(v) != 4 * len(gold) for v in votes.values()):
        raise ValueError("Fact reviews are incomplete")
    packets = build(gold, {k: root / "run" / k for k in ARMS}, 781342)
    key = json.loads((root / "key.json").read_text())
    args.out.mkdir(mode=0o700, exist_ok=False)
    for index, (doc, aliases) in packets.items():
        if key[index] != aliases:
            raise ValueError("Alias drift")
        g = gold[int(index)-1]
        doc.update(reference=g["conflicts"], rationale=g["contrast_reason"])
        (args.out / f"q{index}.json").write_text(json.dumps(doc, ensure_ascii=False))


if __name__ == "__main__":
    main()
