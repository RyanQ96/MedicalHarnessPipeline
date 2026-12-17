"""Check the predeclared single-study scope ablation on independent paired examples."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import alignment, grounded_rank as rank
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from scripts.grounded_rank import CachedJudge, synthetic


def run_pair(row, study, ask):
    payload = row["payload"]
    direct = rank.assess(**payload, ask=ask)
    a, b = [rank.on_answer(payload["targets"], payload[key], ask, study=study, context="inline") for key in "ab"]
    if any(direct[k]["sentence_reviews"] != v["sentence_reviews"] for k, v in zip("ab", (a, b))):
        raise ValueError("The study scope altered a citation judgment")
    return dict(id=row["id"], expected=row["expected"], group=row["group"],
                baseline=direct, scoped_a=a, scoped_b=b, direct=direct["direct"],
                scalar=direct["scalar"], scoped=rank.winner(a["proxy_f1"], b["proxy_f1"]))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--config", default="configs/alignment_q35.toml")
    p.add_argument("--workers", type=int, default=16)
    args = p.parse_args()
    path = Path("eval/ranking_study_transfer.jsonl")
    records = alignment.index(read_jsonl(path))
    ask = CachedJudge(load_config(args.config)["llm"], args.directory / "cache")

    def one(row):
        raw = records[row["id"]]
        if not rank.strings([raw["study"]]) or raw["study"] not in raw["question"]:
            raise ValueError("Study scope must be explicit in the question")
        return run_pair(row, raw["study"], ask)

    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(one, synthetic(path)))
    report = dict(protocol=rank.PROTOCOL, retry_protocol=rank.RETRY_PROTOCOL, config=ask.cfg, workers=args.workers,
                  inputs=digest(records), rows=rows)
    (args.directory / "study_transfer.json").write_text(json.dumps(report, indent=2))
    for key in ("scalar", "scoped", "direct"):
        print(key, sum(r[key] == r["expected"] for r in rows), "correct",
              sum(r[key] in ("a", "b") and r[key] != r["expected"] for r in rows), "wrong")


if __name__ == "__main__":
    main()
