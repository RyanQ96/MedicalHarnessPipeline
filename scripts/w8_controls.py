"""Run frozen semantic checks on paired transfer data. Never pass labels, categories or IDs to the judge."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from medharness.cli import load_config
from medharness.evaluate import read_jsonl
from medharness import grounded_rank as rank
from scripts.grounded_rank import CachedJudge
from scripts.w7_semantic import decide, TRANSFER_SHA

FROZEN = {"alignment_transfer": TRANSFER_SHA,
          "w8_contrasts": "9d008ff1283e8f4b2a2fc4675e18608e289b03f7eeef939fe739811d9cca56c5"}


def assess(rows, ask, pool):
    def judge(row):
        response = decide(ask, row["sentences"], row["nugget"])
        return dict(pair=row["pair_id"], category=row["category"], expected=row["expected"],
                    decision=response["supported"], reason=response["reason"], key=response["key"])

    decisions = list(pool.map(judge, rows))
    groups = defaultdict(list)
    for d in decisions:
        groups[d["pair"]].append(d)
    if any(len(pair) != 2 or {x["expected"] for x in pair} != {False, True} for pair in groups.values()):
        raise ValueError("Unpaired controls")
    return dict(rows=decisions, tp=sum(x["expected"] and x["decision"] for x in decisions),
                fp=sum(not x["expected"] and x["decision"] for x in decisions),
                pairs=len(groups), correct_pairs=sum(all(d["decision"] == d["expected"] for d in v)
                                                    for v in groups.values()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    for config in ["judge_v2", "w6_claims"]:
        cfg = load_config("configs/" + config + ".toml")["llm"]
        ask = CachedJudge(cfg, args.out / "cache")
        with ThreadPoolExecutor(args.workers) as pool:
            for name, expected in FROZEN.items():
                source = Path("eval") / (name + ".jsonl")
                if hashlib.sha256(source.read_bytes()).hexdigest() != expected:
                    raise ValueError("Control input changed")
                report = assess(read_jsonl(source), ask, pool)
                path = args.out / (config + "_" + name + ".json")
                path.write_text(json.dumps(dict(protocol=rank.PROTOCOL, retry=rank.RETRY_PROTOCOL,
                                                model=cfg["model"], sha256=expected, **report), indent=2))
                print(name, cfg["model"], {k: v for k, v in report.items() if k != "rows"}, flush=True)


if __name__ == "__main__":
    main()
