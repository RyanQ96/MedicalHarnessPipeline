"""Anonymous evidence packets for any local SPARK split, with separate keys and paired reads."""
import argparse
import json
from pathlib import Path
import random

from medharness.evaluate import read_jsonl
from scripts.w7_blind import memberships, packet, read_votes
from scripts.w8_metrics import fact_id


def build(gold, runs, seed, *, allow_empty=False):
    rng = random.Random(seed)
    packets = {}
    for i, g in enumerate(gold, 1):
        traces = {name: json.loads((run / "traces" / (g["qid"] + ".json")).read_text())
                  for name, run in runs.items()}
        packets[str(i)] = packet(g, traces, rng, allow_empty=allow_empty)
    return packets


def score(gold, packets, first, second):
    if set(first) != set(packets) or set(second) != set(packets):
        raise ValueError("Incomplete or extraneous review")
    result = {}
    for i, (doc, mapping) in packets.items():
        a, b = memberships(doc, first[i]), memberships(doc, second[i])
        g = gold[int(i)-1]
        for alias, names in mapping.items():
            for name in names:
                rows = result.setdefault(name, {})
                for j, (target, x, y) in enumerate(zip(g["nuggets"], a[alias], b[alias], strict=True)):
                    ident = fact_id(g["qid"], target["id"])
                    if ident in rows:
                        raise ValueError("Duplicate target")
                    groups = [[g for g in reviewer[i][j]["groups"] if set(g) <= set(doc["answers"][alias])]
                              for reviewer in (first, second)]
                    rows[ident] = dict(first=x, second=y, both=x and y, groups=groups)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["prepare", "score"])
    p.add_argument("--gold", required=True, type=Path)
    p.add_argument("--packets", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--seed", type=int, default=781342)
    p.add_argument("--allow-empty", action="store_true", help="Retain an abstention with no supported targets")
    p.add_argument("--runs", nargs="+", required=True, help="name=path")
    p.add_argument("--first", nargs="+", type=Path)
    p.add_argument("--second", nargs="+", type=Path)
    args = p.parse_args()
    if args.packets.resolve() in args.out.resolve().parents:
        p.error("Keep keys and scores separate from the packets")
    runs = {k: Path(v) for k, v in (arg.split("=", 1) for arg in args.runs)}
    if len(runs) != len(args.runs):
        p.error("Repeated run names")
    gold = read_jsonl(args.gold)
    packets = build(gold, runs, args.seed, allow_empty=args.allow_empty)
    if args.mode == "prepare":
        args.packets.mkdir(parents=True, exist_ok=False, mode=0o700)
        for i, (doc, _) in packets.items():
            (args.packets / f"q{i}.json").write_text(json.dumps(doc, ensure_ascii=False))
        result = {i: mapping for i, (_, mapping) in packets.items()}
    else:
        if not args.first or not args.second or {p.resolve() for p in args.first} & {p.resolve() for p in args.second}:
            p.error("Provide two separate reviews")
        for i, (doc, _) in packets.items():
            if doc != json.loads((args.packets / f"q{i}.json").read_text()):
                raise ValueError("Question, answer or citation changed")
        result = score(gold, packets, read_votes(args.first), read_votes(args.second))
        for name, rows in result.items():
            print(name, {k: sum(v[k] for v in rows.values()) for k in ("first", "second", "both")})
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
