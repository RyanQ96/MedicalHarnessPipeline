"""Matched v2 semantic controls. Keep splitting, first pass and recheck distinct."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import strict
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from scripts.oracle_score import PairedJudge


def evaluate_case(ask, row):
    question = row["question"]
    fact = dict(fact=row["nugget"], required={f"e{i}": a for i, a in enumerate(row["atoms"], 1)})
    sentences = [dict(text=t) for t in row["sentences"]]
    claims, _ = strict.split(ask, sentences)
    gaps = [strict.match(ask, c["text"], question, fact)[0] for c in claims]
    intact, _ = strict.match(ask, " ".join(row["sentences"]), question, fact)
    return dict(id=row["pair_id"], expected=row["expected"],
                initial=any(all(g.startswith("recheck:") for g in missing) for missing in gaps),
                split=any(not missing for missing in gaps), joined=not intact, gaps=gaps, joined_gaps=intact)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--cases", default="eval/alignment_controls.jsonl")
    args = p.parse_args()
    judge = PairedJudge(load_config("configs/judge_v2.toml"))
    cases = read_jsonl(args.cases)
    with ThreadPoolExecutor(12) as pool:
        rows = list(pool.map(lambda r: evaluate_case(judge.ask, r), cases))
    args.out.write_text(json.dumps(dict(protocol=judge.fingerprint, cases_hash=digest(cases), rows=rows), indent=2))
    for key in ("initial", "split", "joined"):
        print(key, [sum(r[key] for r in rows if r["expected"] == y) for y in (True, False)])


if __name__ == "__main__":
    main()
