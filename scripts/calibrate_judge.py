"""Run from the repository root with the package installed in editable mode.

.venv/bin/python scripts/calibrate_judge.py --out data/w2/calibration \
  --runs data/w1/{base,paired,mechbase,mech} \
  --gold data/w1/gold.jsonl eval/dev_mechanism_gold.jsonl

Give reviewers only blind.jsonl (random sample) or triage.jsonl (targeted).
The second read uses the writer model itself. This is a disagreement audit,
not human calibration. Finite-pool 95% intervals include pair sampling error
only, conditional on fixed reviewer decisions over these existing dev outputs.
"""
import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import calibration as audit
from medharness.evaluate import digest
from medharness.llm import LLM
from medharness.pilot import load


def write_once(path, records):
    if path.exists():
        if load(path) != records:
            raise ValueError(f"Changed sample or reviews. Choose a fresh directory instead of {path.parent}")
        return
    with path.open("x", encoding="utf-8") as out:
        for record in records:
            print(json.dumps(record, ensure_ascii=False), file=out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", nargs="+", type=Path, required=True)
    parser.add_argument("--gold", nargs="+", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--prepare-only", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    args.out.mkdir(parents=True, exist_ok=True)
    pairs = audit.population(args.runs, args.gold)
    rows, keys = audit.sample(pairs, seed=args.seed)
    write_once(args.out / "blind.jsonl", rows)
    write_once(args.out / "private.jsonl", keys)
    if args.prepare_only:
        return

    llm = LLM("http://127.0.0.1:30002", "Qwen/Qwen3.5-35B-A3B")
    path = args.out / "reviews.jsonl"
    reviews = load(path) if path.exists() and path.stat().st_size else []
    rubric = digest([audit.RUBRIC, audit.SCHEMA])
    if any(r["rubric"] != rubric or r["usage"]["model"] != llm.model for r in reviews):
        raise ValueError("Stale review model or rubric")
    done = {r["id"] for r in reviews}
    pending = [r for r in rows if r["id"] not in done]
    with path.open("a", encoding="utf-8") as out, ThreadPoolExecutor(args.workers) as pool:
        for review in pool.map(lambda row: audit.review_one(llm, row), pending):
            print(json.dumps(review, ensure_ascii=False), file=out, flush=True)
            reviews.append(review)
    metrics = audit.report(keys, reviews)
    priority = audit.triage(rows, keys, reviews, args.seed)
    write_once(args.out / "triage.jsonl", priority)
    results = dict(seed=args.seed, reviewer=llm.model, rubric=rubric, judge=keys[0]["judge"],
                   protocol=keys[0]["protocol"], population_hash=digest(pairs), triage=len(priority),
                   scope="Model agreement only. Same writer family. Intervals cover finite-pool sampling only.",
                   **metrics)
    text = json.dumps(results, indent=2)
    (args.out / "report.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
