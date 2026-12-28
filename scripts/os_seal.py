"""Seal the official-style (OS) evaluation set: re-check every authored item against the local corpus and freeze a
question-only input, a private gold file, a manifest and a benchmark-registry entry.

Checks (all deterministic; a failing item is reported and left out, never repaired here):
  sources    2-3 distinct PMIDs, each in the local PubMed snapshot with a PMCID in the PMC whitelist, year >= 2016,
             no retraction/erratum types, none used by any earlier gold file under eval/
  nuggets    4-8, ids n1..nk, importance vital|okay (>= 2 vital), key_elements non-empty, source_pmid among the
             sources, every source cited by some nugget; source_ids are abstract sentences "<PMID>#a<N>" of that
             PMID or passages "<PMCID>:<i>" of its article, and source_span is a verbatim substring (whitespace
             normalized) of the referenced text
  question   one question, not a duplicate of an earlier question, contains no PMID, title, nugget text or span
  answer     reference_answer non-empty and cites [1]..[k] for its k sources

usage: .venv/bin/python scripts/os_seal.py --items data/os24/source/items.jsonl --name os24 --date 2026-12-28 [--max 24]
"""
import argparse
import glob
import hashlib
import json
import os
import re
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from medharness.corpus import sentences  # noqa: E402
from os_corpus import _pmc, _pubmed, pmc_passages, prior_pmids, EXCLUDE_TYPES  # noqa: E402


def norm(s):
    return " ".join((s or "").casefold().split())


def ws(s):
    return " ".join((s or "").split())


def prior_questions():
    out = set()
    for f in glob.glob(os.path.join(ROOT, "eval", "*.jsonl")):
        for line in open(f, encoding="utf-8"):
            if line.strip():
                try:
                    g = json.loads(line)
                except ValueError:
                    continue
                for k in ("question", "info_need"):
                    if isinstance(g.get(k), str):
                        out.add(norm(g[k]))
    return out


def check(item, pm, pmc, prior, prior_q, seen_pmids):
    errs = []
    srcs = item.get("sources") or []
    pmids = [str(s.get("source_pmid", "")) for s in srcs]
    if not (2 <= len(pmids) <= 3) or len(set(pmids)) != len(pmids):
        errs.append("sources: need 2-3 distinct PMIDs")
    docs, texts = {}, {}
    for s, p in zip(srcs, pmids):
        d = pm.get("pmid", p)
        if not d:
            errs.append(f"source {p}: not in local PubMed"); continue
        docs[p] = d
        pmcid = d.get("pmcid")
        if not pmcid or pmc.get("pmcid", pmcid) is None:
            errs.append(f"source {p}: no PMC whitelist full text")
        if s.get("pmcid") and s.get("pmcid") != pmcid:
            errs.append(f"source {p}: pmcid mismatch {s.get('pmcid')} vs {pmcid}")
        if (d.get("year") or 0) < 2016:
            errs.append(f"source {p}: year {d.get('year')} < 2016")
        if set(d.get("pub_types") or []) & EXCLUDE_TYPES:
            errs.append(f"source {p}: excluded publication type")
        if p in prior:
            errs.append(f"source {p}: used by earlier gold {sorted(prior[p])[:2]}")
        if p in seen_pmids:
            errs.append(f"source {p}: shared with another OS item {seen_pmids[p]}")
        texts[p] = dict(abstract=sentences(d.get("abstract") or ""), pmcid=pmcid,
                        passages={x["pid"]: x.get("text", "") for x in (pmc_passages(pmc, pmcid) if pmcid else [])})
    nug = item.get("nuggets") or []
    if not (4 <= len(nug) <= 8):
        errs.append(f"nuggets: {len(nug)} not in 4-8")
    if [n.get("id") for n in nug] != [f"n{i}" for i in range(1, len(nug) + 1)]:
        errs.append("nuggets: ids must be n1..nk")
    if sum(n.get("importance") == "vital" for n in nug) < 2 or any(n.get("importance") not in ("vital", "okay") for n in nug):
        errs.append("nuggets: importance must be vital|okay with >= 2 vital")
    cited = Counter()
    q = norm(item.get("question"))
    for n in nug:
        nid, p = n.get("id"), str(n.get("source_pmid", ""))
        if p not in texts:
            errs.append(f"{nid}: source_pmid {p} not a checked source"); continue
        cited[p] += 1
        if not n.get("text", "").strip() or not n.get("key_elements"):
            errs.append(f"{nid}: empty text or key_elements")
        ids, span = n.get("source_ids") or [], ws(n.get("source_span"))
        if not ids or not span:
            errs.append(f"{nid}: missing source_ids/source_span"); continue
        pieces = []
        for sid in ids:
            m_a, m_p = re.fullmatch(r"(\d+)#a(\d+)", sid), re.fullmatch(r"(PMC\d+):(\d+)", sid)
            if m_a and m_a[1] == p and int(m_a[2]) < len(texts[p]["abstract"]):
                pieces.append(texts[p]["abstract"][int(m_a[2])])
            elif m_p and m_p[1] == texts[p]["pmcid"] and sid in texts[p]["passages"]:
                pieces.append(texts[p]["passages"][sid])
            else:
                errs.append(f"{nid}: bad source id {sid} for PMID {p}")
        if pieces and span not in ws(" ".join(pieces)):
            errs.append(f"{nid}: source_span not verbatim in {ids}")
        if norm(n.get("text")) and norm(n.get("text")) in q or norm(span) in q:
            errs.append(f"{nid}: question leaks nugget text/span")
    for p in pmids:
        if p in texts and not cited[p]:
            errs.append(f"source {p}: cited by no nugget")
    if not q or q in prior_q:
        errs.append("question: empty or duplicates an earlier question")
    for p, d in docs.items():
        if p in q or (d.get("title") and norm(d["title"]) in q):
            errs.append(f"question: names source {p}")
    ra = item.get("reference_answer") or ""
    if not ra.strip() or any(f"[{i}]" not in ra for i in range(1, len(pmids) + 1)):
        errs.append("reference_answer: empty or missing [i] citations")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--items", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--max", type=int, default=24)
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--role", default="sealed official-style evaluation (aggregate scores only; no prompt tuning on its items)")
    a = ap.parse_args()
    pm, pmc = _pubmed(), _pmc()
    prior, prior_q = prior_pmids(), prior_questions()
    items = [json.loads(l) for l in open(a.items, encoding="utf-8") if l.strip()]
    ok, seen, report = [], {}, []
    for i, it in enumerate(items):
        errs = check(it, pm, pmc, prior, prior_q, seen)
        report.append(dict(row=i, domain=it.get("domain"), form=it.get("form"), errors=errs))
        if not errs:
            ok.append(it)
            for s in it["sources"]:
                seen[str(s["source_pmid"])] = f"row {i}"
    for r in report:
        print(f"row {r['row']:2d} {r['domain'] or '':12s} {r['form'] or '':16s} " + ("OK" if not r["errors"] else "; ".join(r["errors"])))
    print(f"{len(ok)}/{len(items)} items pass")
    if a.check_only:
        return
    # balance: at most ceil(max/domains) per domain, in input order
    doms = sorted({it.get("domain") for it in ok})
    per = -(-a.max // max(1, len(doms)))
    chosen, cnt = [], Counter()
    for it in ok:
        if cnt[it.get("domain")] < per and len(chosen) < a.max:
            chosen.append(it); cnt[it.get("domain")] += 1
    up = a.name.upper()
    qfile = os.path.join(ROOT, "eval", f"v2_{a.name}_questions.jsonl")
    gfile = os.path.join(ROOT, "eval", f"v2_{a.name}_gold.jsonl")
    for f in (qfile, gfile):
        if os.path.exists(f):
            sys.exit(f"refusing to overwrite {f}")
    with open(qfile, "w", encoding="utf-8") as fq, open(gfile, "w", encoding="utf-8") as fg:
        for k, it in enumerate(chosen, 1):
            qid = f"{up}_{k:02d}"
            fq.write(json.dumps(dict(info_need_id=qid, info_need=it["question"]), ensure_ascii=False) + "\n")
            fg.write(json.dumps(dict(
                qid=qid, question=it["question"], stratum=it.get("domain"), form=it.get("form"),
                topic_family=it.get("topic_family"), source=f"{up}: agent-authored from corpus text, independently verified, sealed {a.date}",
                reference_answer=it["reference_answer"], pmids=[str(s["source_pmid"]) for s in it["sources"]],
                sources=it["sources"], nuggets=[{k2: n[k2] for k2 in ("id", "text", "importance", "key_elements", "source_pmid", "source_ids", "source_span")} for n in it["nuggets"]],
                conflicts=it.get("conflicts") or []), ensure_ascii=False) + "\n")
    sha = {os.path.basename(f): hashlib.sha256(open(f, "rb").read()).hexdigest() for f in (qfile, gfile)}
    man = dict(name=a.name, date=a.date, n=len(chosen), nuggets=sum(len(it["nuggets"]) for it in chosen),
               strata=dict(Counter(it.get("domain") for it in chosen)), forms=dict(Counter(it.get("form") for it in chosen)),
               files=sha, failed=[r for r in report if r["errors"]])
    os.makedirs(os.path.join(ROOT, "data", a.name, "locked"), exist_ok=True)
    json.dump(man, open(os.path.join(ROOT, "data", a.name, "locked", "manifest.json"), "w"), indent=1, ensure_ascii=False)
    reg_path = os.path.join(ROOT, "eval", "v2_benchmark.json")
    reg = json.load(open(reg_path)) if os.path.exists(reg_path) else dict(version=1, sets={})
    reg["sets"][a.name] = dict(role=a.role,
                               questions=os.path.basename(qfile), gold=os.path.basename(gfile), n=man["n"], nuggets=man["nuggets"],
                               strata=man["strata"], forms=man["forms"], sha256=sha, sealed=a.date)
    reg["version"] = reg.get("version", 1) + (1 if a.name in reg["sets"] else 0)
    json.dump(reg, open(reg_path, "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in man.items() if k != "failed"}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
