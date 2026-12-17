"""Post-hoc stress test for incorrect study attribution. See the frozen ranking report first."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import alignment, grounded_rank as rank
from medharness.evaluate import digest, read_jsonl
from scripts.grounded_rank import CachedJudge, synthetic
from scripts.rank_ablation import study_pairs


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--context", choices=("separate", "cited"), default="cited")
    args = p.parse_args()
    directory = args.directory
    old = json.loads((directory / "study_transfer.json").read_text())
    sheet = Path("eval/ranking_study_transfer.jsonl")
    studies = alignment.index(read_jsonl(sheet))
    if old["inputs"] != digest(studies) or old["protocol"] != rank.PROTOCOL:
        raise ValueError("Changed transfer set")
    ask = CachedJudge(old["config"], directory / "cache")
    pairs = list(study_pairs()) + [dict(r, study=studies[r["id"]]["study"]) for r in synthetic(sheet)]

    def score(item):
        p = item["payload"]
        a, b = [rank.on_answer(p["targets"], p[k], ask, study=item["study"], context=args.context) for k in "ab"]
        return dict(id=item["id"], expected=item["expected"], group=item["group"], a=a, b=b,
                    scoped=rank.winner(a["proxy_f1"], b["proxy_f1"]))

    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(score, pairs))
    out = dict(protocol=rank.SCOPE_PROTOCOL if args.context == "separate" else rank.PROTOCOL,
               context=args.context, config=ask.cfg, inputs=digest(pairs), rows=rows)
    (directory / (args.context + ".json")).write_text(json.dumps(out, indent=2))
    for prefix in ("R", "S"):
        sample = [row for row in rows if row["id"].startswith(prefix)]
        print(prefix, len(sample), sum(r["scoped"] == r["expected"] for r in sample),
              [(r["id"], r["scoped"]) for r in sample if r["scoped"] != r["expected"]])


if __name__ == "__main__":
    main()
