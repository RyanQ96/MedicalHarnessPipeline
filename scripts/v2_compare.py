"""Paired comparison of two judged runs on the same questions: macro scores by stratum, paired bootstrap CI of the
GNF1 difference, and per-question wins/losses.  python3 scripts/v2_compare.py BASE_RUN CAND_RUN GOLD.jsonl [--out f.json]"""
import json
import random
import sys
from collections import defaultdict

base, cand, gold = sys.argv[1], sys.argv[2], sys.argv[3]
out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
A = json.load(open(f"{base}/eval/scores.json"))["per_question"]
B = json.load(open(f"{cand}/eval/scores.json"))["per_question"]
G = {json.loads(l)["qid"]: json.loads(l) for l in open(gold) if l.strip()}
qs = sorted(set(A) & set(B))
strata = defaultdict(list)
for q in qs:
    strata[G.get(q, {}).get("stratum") or ("official" if q.startswith("PMT2") else "other")].append(q)
strata["ALL"] = qs
keys = ["GNP", "GNR", "GNF1", "GNF1_excerpt", "GNF1_strict"]


def m(S, qq, k):
    v = [S[q]["mean"].get(k) for q in qq]
    return None if not v or any(x is None for x in v) else 100 * sum(v) / len(v)


rep = {"base": base, "cand": cand, "n": len(qs), "strata": {}}
for name, qq in sorted(strata.items()):
    rep["strata"][name] = {"n": len(qq), "base": {k: m(A, qq, k) for k in keys}, "cand": {k: m(B, qq, k) for k in keys}}
diffs = [B[q]["mean"]["GNF1"] - A[q]["mean"]["GNF1"] for q in qs]
rng = random.Random(0)
boots = sorted(100 * sum(rng.choice(diffs) for _ in diffs) / len(diffs) for _ in range(10000))
rep["delta_GNF1"] = 100 * sum(diffs) / len(diffs)
rep["delta_GNF1_ci95"] = [boots[249], boots[9749]]
rep["wins"] = sum(d > 0.02 for d in diffs)
rep["losses"] = sum(d < -0.02 for d in diffs)
rep["ties"] = len(diffs) - rep["wins"] - rep["losses"]
rep["per_question"] = {q: {"base": round(100 * A[q]["mean"]["GNF1"], 1), "cand": round(100 * B[q]["mean"]["GNF1"], 1)} for q in qs}
for name, r in rep["strata"].items():
    f = lambda d: " ".join(f"{k} {d[k]:5.1f}" if d[k] is not None else f"{k}   -  " for k in keys)
    print(f"{name:15s} n={r['n']:2d} | base {f(r['base'])}\n{'':20s}| cand {f(r['cand'])}")
print(f"delta GNF1 {rep['delta_GNF1']:+.1f} (95% CI {rep['delta_GNF1_ci95'][0]:+.1f} to {rep['delta_GNF1_ci95'][1]:+.1f}); wins {rep['wins']} losses {rep['losses']} ties {rep['ties']}")
if out:
    json.dump(rep, open(out, "w"), indent=1)
