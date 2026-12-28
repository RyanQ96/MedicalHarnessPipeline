"""Component replay of first-round retrieval with recorded plans: how many gold papers reach the candidate pool and
the chosen reading set, for several values of `rank_slots` (0 = current behaviour: fused top-200 only).

No LLM is called: the plan (queries, facets, named studies, year window) comes from each run's trace. The follow-up
round is not replayed. Gold papers = `pmids` plus nugget `source_pmid` of the gold files; papers missing from the
local corpus are counted separately.

usage: CUDA_VISIBLE_DEVICES=4 .venv/bin/python scripts/v2_retrieval_replay.py --runs v2-dev34-r1l1 v2-heldout40-v21l \
         --gold eval/v2_final34_gold.jsonl eval/v2_heldout40_gold.jsonl --slots 0 5 10 --out /tmp/replay.json
"""
import argparse
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def gold_pmids(paths):
    out = {}
    for p in paths:
        for line in open(p, encoding="utf-8"):
            if line.strip():
                g = json.loads(line)
                ids = [str(x) for x in g.get("pmids", []) or []]
                ids += [str(n["source_pmid"]) for n in g.get("nuggets", []) if n.get("source_pmid")]
                out[g["qid"]] = list(dict.fromkeys(ids))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--gold", nargs="+", required=True)
    ap.add_argument("--slots", nargs="+", type=int, default=[0, 5])
    ap.add_argument("--variants", default="", help='JSON {"name": {cfg overrides}}; replaces --slots')
    ap.add_argument("--out", required=True)
    ap.add_argument("--device", default="cuda:0")
    a = ap.parse_args()
    os.chdir(ROOT)
    from spark2.pipeline import Pipeline
    from spark2.search import Reranker, Retriever
    ret, rr = Retriever("data/index/pubmed", "data/index/pmc"), Reranker("data/models/medcpt", device=a.device)
    gold = gold_pmids(a.gold)
    variants = json.loads(a.variants) if a.variants else {k: {"rank_slots": k} for k in a.slots}
    rows = []
    for run in a.runs:
        for f in sorted(glob.glob(f"runs/{run}/traces/*.json")):
            tr = json.load(open(f))
            qid = tr["qid"]
            if qid not in gold:
                continue
            g = gold[qid]
            in_corpus = [p for p in g if ret.get_pubmed(p)]
            for k, cfg in variants.items():
                pipe = Pipeline(None, ret, rr, cfg=cfg)
                t0 = time.time()
                ranked, _ = pipe._retrieve_sync(tr["question"], tr["plan"])
                pool = {r["key"] for r in ranked}
                chosen = {r["key"] for r in ranked if r["chosen"]}
                rows.append(dict(run=run, qid=qid, slots=k, pool=len(pool), gold=len(g), gold_in_corpus=len(in_corpus),
                                 gold_pool=[p for p in in_corpus if p in pool], gold_chosen=[p for p in in_corpus if p in chosen],
                                 secs=round(time.time() - t0, 2)))
            print(qid, [(r["slots"], r["pool"], len(r["gold_pool"]), len(r["gold_chosen"])) for r in rows[-len(variants):]], flush=True)
    json.dump(rows, open(a.out, "w"), indent=1)
    for k in variants:
        rs = [r for r in rows if r["slots"] == k]
        gi = sum(r["gold_in_corpus"] for r in rs)
        print(f"variant={k}: pool {sum(r['pool'] for r in rs) / len(rs):6.1f}  gold in corpus {gi}  "
              f"in pool {sum(len(r['gold_pool']) for r in rs)} ({100 * sum(len(r['gold_pool']) for r in rs) / max(gi, 1):.1f}%)  "
              f"chosen {sum(len(r['gold_chosen']) for r in rs)} ({100 * sum(len(r['gold_chosen']) for r in rs) / max(gi, 1):.1f}%)  "
              f"secs/q {sum(r['secs'] for r in rs) / len(rs):.1f}")


if __name__ == "__main__":
    main()
