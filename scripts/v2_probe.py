"""Read-only corpus probe for error analysis (CPU only): BM25 search over the PubMed index, or look up PMIDs.

usage:
  .venv/bin/python scripts/v2_probe.py search "ibrutinib resistance ITPKB" [-k 20] [--years 2019 2025]
  .venv/bin/python scripts/v2_probe.py pmid 34248972 29259203
  .venv/bin/python scripts/v2_probe.py phrase "IMpassion130 ClinicalTrials.gov"
"""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["search", "pmid", "phrase"])
    ap.add_argument("args", nargs="+")
    ap.add_argument("-k", type=int, default=15)
    ap.add_argument("--years", nargs=2, type=int, default=None)
    ap.add_argument("--abstract", action="store_true", help="print abstracts too")
    a = ap.parse_args()
    os.chdir(ROOT)
    from spark2.search import Retriever
    R = Retriever()
    lo, hi = (a.years or (None, None))
    if a.mode == "pmid":
        for p in a.args:
            d = R.pubmed.get("pmid", str(p)) if hasattr(R, "pubmed") else None
            if d is None:
                from medharness.index import pubmed
                d = pubmed("data/index/pubmed").get("pmid", str(p))
            if not d:
                print(p, "NOT IN CORPUS")
                continue
            print(f"{p} | {d.get('year')} | {d.get('journal')} | {d.get('title')}")
            print("   pub_types:", d.get("pub_types"), "| pmcid:", d.get("pmcid"))
            if a.abstract:
                print("   ", (d.get("abstract") or "")[:3000])
        return
    q = " ".join(a.args)
    hits = R.phrase_search(q, k=a.k, year_lo=lo, year_hi=hi) if a.mode == "phrase" else R.pubmed_search(q, k=a.k, year_lo=lo, year_hi=hi)
    for h in hits:
        d = h if isinstance(h, dict) else getattr(h, "__dict__", {})
        print(f"{d.get('pmid') or d.get('key')} | {d.get('year')} | {(d.get('title') or '')[:150]}")
        if a.abstract:
            print("   ", (d.get("abstract") or "")[:1500])


if __name__ == "__main__":
    main()
