"""Prepare second-stage anonymous reviews only after both sets of fact votes."""
from pathlib import Path
import argparse
import json
from medharness.evaluate import read_jsonl
from scripts.w12_report import check_votes, load
from scripts.w12_run import ARMS
from scripts.w8_blind import build


def main(argv=None, *, arms=ARMS, allow_empty=False):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args(argv)
    root = args.root
    gold = read_jsonl(root / "locked/gold.jsonl")
    check_votes(gold, load(root / "votes.json"), arms)
    packets = build(gold, {k: root / "run" / k for k in arms}, 781342, allow_empty=allow_empty)
    key = load(root / "key.json")
    if key != {index: aliases for index, (_, aliases) in packets.items()}:
        raise ValueError("Alias drift")
    args.out.mkdir(mode=0o700, exist_ok=False)
    for index, (doc, _) in packets.items():
        g = gold[int(index)-1]
        doc.update(reference=g["conflicts"], rationale=g["contrast_reason"])
        (args.out / f"q{index}.json").write_text(json.dumps(doc, ensure_ascii=False))


if __name__ == "__main__":
    main()
