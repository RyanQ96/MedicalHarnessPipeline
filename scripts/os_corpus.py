"""Corpus access for building the official-style (OS) evaluation set: search the local SPARK PubMed snapshot and the
PMC open-access passages, read abstracts as numbered sentences and full texts as numbered passages, and check overlap
with earlier gold sets. Every quotable piece of text has a stable id that the seal script re-checks verbatim:
  abstract sentence  -> "<PMID>#a<N>"  (medharness.corpus.sentences of the stored abstract, 0-based)
  PMC passage        -> "<PMCID>:<i>"   (passage i of the article in the PMC index)

usage (run from the repo root with .venv/bin/python):
  scripts/os_corpus.py search "query words" [--k 20] [--since 2018] [--pmc-only] [--no-reviews]
  scripts/os_corpus.py pmc-search "query words" [--k 20]
  scripts/os_corpus.py get PMID                      # metadata, PMCID, numbered abstract sentences
  scripts/os_corpus.py passages PMCID [--grep REGEX] [--full]   # numbered full-text passages
  scripts/os_corpus.py prior PMID [PMID ...]         # which earlier gold sets already use these PMIDs
"""
import argparse
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from medharness import index  # noqa: E402
from medharness.corpus import sentences  # noqa: E402

REVIEW_TYPES = {"Review", "Systematic Review", "Meta-Analysis"}
EXCLUDE_TYPES = {"Retracted Publication", "Retraction of Publication", "Published Erratum", "Comment", "Editorial"}


def _pubmed():
    return index.pubmed(os.path.join(ROOT, "data/index/pubmed"))


def _pmc():
    return index.pmc(os.path.join(ROOT, "data/index/pmc"))


def pmc_passages(pmc, pmcid):
    hits = pmc._hits(pmc.term("pmcid", pmcid), 5000)
    return sorted(hits, key=lambda h: int(h["pid"].split(":")[1]))


def pmcid_in_whitelist(pmc, pmcid):
    return bool(pmcid) and pmc.get("pmcid", pmcid) is not None


def prior_pmids():
    out = {}
    for f in sorted(glob.glob(os.path.join(ROOT, "eval", "*gold*.jsonl"))):
        name = os.path.basename(f)
        for line in open(f, encoding="utf-8"):
            if not line.strip():
                continue
            g = json.loads(line)
            ids = {str(p) for p in g.get("pmids", []) or []}
            ids |= {str(n["source_pmid"]) for n in g.get("nuggets", []) if n.get("source_pmid")}
            ids |= {str(s["source_pmid"]) for s in g.get("sources", []) or [] if s.get("source_pmid")}
            for p in ids:
                out.setdefault(p, set()).add(f"{name}:{g.get('qid') or g.get('info_need_id')}")
    return out


def cmd_search(a):
    pm = _pubmed()
    must = [index.year_range(pm, a.since, None)] if a.since else []
    hits = pm.search(a.query, k=a.k * (6 if (a.pmc_only or a.no_reviews) else 1), must=must)
    pmc = _pmc() if a.pmc_only else None
    n = 0
    for h in hits:
        types = set(h.get("pub_types") or [])
        if types & EXCLUDE_TYPES or (a.no_reviews and types & REVIEW_TYPES):
            continue
        if pmc is not None and not pmcid_in_whitelist(pmc, h.get("pmcid")):
            continue
        print(f"PMID {h['pmid']} | {h.get('pmcid') or '-'} | {h.get('year')} | {h.get('journal', '')[:40]} | "
              f"{','.join(sorted(types))[:60]} | {h.get('title', '')[:200]}")
        n += 1
        if n >= a.k:
            break


def cmd_pmc_search(a):
    pmc = _pmc()
    for h in pmc.search(a.query, k=a.k):
        print(f"{h['pid']} | PMID {h.get('pmid') or '-'} | {h.get('section', '')[:40]} | {h.get('text', '')[:300]}")


def cmd_get(a):
    pm, pmc = _pubmed(), _pmc()
    d = pm.get("pmid", a.pmid)
    if not d:
        print("not in the local PubMed snapshot")
        return
    pmcid = d.get("pmcid")
    print(f"PMID {d['pmid']} | PMCID {pmcid or '-'} (in PMC whitelist: {pmcid_in_whitelist(pmc, pmcid)})")
    print(f"year {d.get('year')} | journal {d.get('journal')} | types {d.get('pub_types')}")
    print(f"authors {', '.join((d.get('authors') or [])[:6])}")
    print(f"title: {d.get('title')}")
    for i, s in enumerate(sentences(d.get("abstract") or "")):
        print(f"[{d['pmid']}#a{i}] {s}")


def cmd_passages(a):
    pmc = _pmc()
    ps = pmc_passages(pmc, a.pmcid)
    if not ps:
        print("no passages: not in the PMC whitelist index")
        return
    rx = re.compile(a.grep, re.I) if a.grep else None
    for p in ps:
        if rx and not rx.search(p.get("text", "")):
            continue
        t = p.get("text", "")
        print(f"[{p['pid']}] ({p.get('kind')}/{p.get('section', '')[:50]}) {t if a.full else t[:400]}")


def cmd_prior(a):
    pri = prior_pmids()
    for p in a.pmids:
        print(f"{p}: {sorted(pri.get(str(p), [])) or 'not used'}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("query"); s.add_argument("--k", type=int, default=20)
    s.add_argument("--since", type=int); s.add_argument("--pmc-only", action="store_true"); s.add_argument("--no-reviews", action="store_true")
    s = sub.add_parser("pmc-search"); s.add_argument("query"); s.add_argument("--k", type=int, default=20)
    s = sub.add_parser("get"); s.add_argument("pmid")
    s = sub.add_parser("passages"); s.add_argument("pmcid"); s.add_argument("--grep"); s.add_argument("--full", action="store_true")
    s = sub.add_parser("prior"); s.add_argument("pmids", nargs="+")
    a = ap.parse_args()
    {"search": cmd_search, "pmc-search": cmd_pmc_search, "get": cmd_get, "passages": cmd_passages, "prior": cmd_prior}[a.cmd](a)


if __name__ == "__main__":
    main()
