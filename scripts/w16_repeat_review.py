"""Prepare a separate masked read of questions with changed repeat outputs."""
import argparse
import json
import random
from pathlib import Path

from scripts.w7_blind import packet
from scripts.w8_blind import score


def prepare(root):
    rng = random.Random(34918)
    runs = json.loads((root/"repeat.json").read_text())
    gold = list(map(json.loads, (root/"locked/gold.jsonl").read_text().splitlines()))
    changed = {r["qid"] for r in runs if not r["exact"]}
    subset = [g for g in gold if g["qid"] in changed]
    packets = {}
    for i, g in enumerate(subset, 1):
        qid = g["qid"]
        sample = {a: json.loads((root/"run"/a/"traces"/(qid+".json")).read_text()) for a in "ACD"}
        for r in runs:
            if r["qid"] == qid:
                sample[r["arm"]+str(r["repeat"])] = dict(sample["A"], answer=r["answer"])
        packets[str(i)] = packet(g, sample, rng, allow_empty=True)
    return packets, subset


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=Path)
    p.add_argument("path", type=Path)
    p.add_argument("--score", action="store_true")
    args = p.parse_args()
    packets, gold = prepare(args.root)
    if not args.score:
        args.path.mkdir(mode=0o700)
        for n, (doc, _) in packets.items():
            (args.path/f"q{n}.json").write_text(json.dumps(doc, ensure_ascii=False))
        print("Packets", len(packets))
    else:
        for n, (doc, _) in packets.items():
            if json.loads((args.path/f"q{n}.json").read_text()) != doc:
                raise ValueError("Mismatched repeat packet")
        votes = score(gold, packets, *(json.loads((args.path/f"{name}.json").read_text())
                                      for name in ["first", "second"]))
        (args.root/"repeat-votes.json").write_text(json.dumps(votes, indent=2))
        for k, v in votes.items():
            print(k, [i for i, x in v.items() if x["both"]])
