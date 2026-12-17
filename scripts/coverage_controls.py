"""Create a positive and a leave-one-out answer for each sourced dev finding."""
import argparse
import json
from pathlib import Path

from medharness import strict
from medharness.evaluate import read_jsonl


def cases(gold):
    for g in gold:
        if len(g["nuggets"]) < 2:
            raise ValueError("Leave-one-out requires multiple facts")
        for target in g["nuggets"]:
            for arm in ("present", "omitted"):
                qid = f"{g['qid']}_{target['id']}_{arm}"
                facts = [n for n in g["nuggets"] if n != target or arm == "present"]
                if (arm == "omitted" and any(n["text"] == target["text"] for n in facts)):
                    raise ValueError("Duplicate target in control")
                yield dict(g, qid=qid, nuggets=[target]), strict.positive_control(dict(g, qid=qid, nuggets=facts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    dev = [g for g in read_jsonl(args.gold) if all(n.get("source_span") for n in g["nuggets"])]
    rows = list(cases(dev))
    if not rows or len({g["qid"] for g, _ in rows}) != len(rows):
        raise ValueError("Empty or duplicate controls")
    args.out.mkdir(parents=True, exist_ok=False)
    for name, group in zip(("gold", "answers"), zip(*rows), strict=True):
        (args.out / (name + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in group))


if __name__ == "__main__":
    main()
