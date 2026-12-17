"""Scorer-only diagnostic: test one literal reference against its own probe as submitted citations."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import evaluate, index, strict
from medharness.cli import load_config
from scripts.oracle_inputs import load_inputs
from scripts.oracle_score import PairedJudge


def control(ask, question, rubric, excerpts):
    """Check the unsplit target, then the actual v2 split. No Writer ever receives these strings."""
    def assess(text):
        gaps, _ = strict.match(ask, text, question, rubric)
        sources, _ = strict.support(ask, text, excerpts)
        return dict(text=text, missing=gaps, supported=bool(sources))

    target = rubric["fact"]
    whole = assess(target)
    split, _ = strict.split(ask, [dict(text=target)])
    parts = [assess(item["text"]) for item in split]
    return dict(whole=whole, split=parts, exact_match=not whole["missing"],
                exact_support=whole["supported"], split_match=any(not x["missing"] for x in parts),
                split_supported_match=any(not x["missing"] and x["supported"] for x in parts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    cfg = load_config("configs/judge_v2.toml")
    judge = PairedJudge(cfg)
    sources, bundles = load_inputs(index.pubmed("data/index/pubmed"), index.pmc("data/index/pmc"))
    tasks = {}
    for g in evaluate.read_jsonl(cfg["gold"]):
        qid = g["qid"]
        spans = {x["id"]: x for x in sources[qid]["spans"]}
        for nid, ids in bundles[qid].items():
            papers = {}
            for sid in ids:
                sp = spans[sid]
                papers.setdefault(sp["key"], []).append(sp["text"])
            excerpts = {k: " ... ".join(v) for k, v in papers.items()}
            tasks[f"{qid}/{nid}"] = (g["question"], strict.rubric(g)[nid], excerpts)
    with ThreadPoolExecutor(12) as pool:
        results = dict(zip(tasks, pool.map(lambda task: control(judge.ask, *task), tasks.values()), strict=True))
    fields = ["exact_match", "exact_support", "split_match", "split_supported_match"]
    totals = {k: sum(r[k] for r in results.values()) for k in fields}
    args.output.write_text(json.dumps(dict(protocol=judge.fingerprint, totals=totals, cases=results),
                                      ensure_ascii=False, indent=2))
    print(totals)
    for k in fields:
        print(k, "missed", [i for i, r in results.items() if not r[k]])


if __name__ == "__main__":
    main()
