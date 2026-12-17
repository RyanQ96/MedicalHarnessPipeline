"""Swap only the semantic matcher for the frozen Writer model. Offline diagnostic, no reward.

Retain Qwen3's original citation screen. The Writer can favor its own style, so
a change in coverage alone is not evidence of a better scoring rule.
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness.cli import load_config
from medharness.evaluate import digest
from scripts import w7_semantic as semantic


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    cfg = load_config(semantic.w7.ROOT / "configs/w6_claims.toml")["llm"]
    if cfg["model"] != "Qwen/Qwen3.5-35B-A3B":
        parser.error("Expected the W6 Writer")
    if len({p.name for p in args.runs}) != len(args.runs) or any(
            p.name == "controls" or p.parent.resolve() == args.out.resolve() for p in args.runs):
        parser.error("Use distinct names and a separate directory")
    protocol = dict(model=cfg["model"], config_hash=digest(cfg), support=semantic.QUALITY,
                    matcher=semantic.rank.PROTOCOL, retry=semantic.rank.RETRY_PROTOCOL, calibrated=False)
    gold, verified = semantic.w7.frozen_targets()
    ask = semantic.CachedJudge(cfg, args.out / "cache")

    def save(name, result):
        dest = args.out / (name + ".json")
        if dest.exists() and json.loads(dest.read_text())["protocol"] != protocol:
            raise ValueError("Refusing to overwrite another protocol")
        dest.write_text(json.dumps(dict(protocol=protocol, **result), ensure_ascii=False, indent=2) + "\n")

    with ThreadPoolExecutor(args.workers) as pool:
        test = semantic.controls(ask, pool)
        save("controls", test)
        print("tp fp", test["tp"], test["fp"], flush=True)
        for run in args.runs:
            source = semantic.inputs(run, run.with_name(run.name + ".json"))
            report = semantic.assess(source, gold, verified, ask, pool)
            save(run.name, report)
            print(run.name, report["coverage"]["all"]["covered"], flush=True)


if __name__ == "__main__":
    main()
