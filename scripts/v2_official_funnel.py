"""Per-question funnel files for first-error analysis: everything needed to trace each gold nugget through one run.

For each question and run, writes <out>/<qid>.<run>.json with: the gold nuggets and reference PMIDs (with corpus
metadata and where each reference paper went: candidate rank, chosen, read in round 1 / follow-up, cards, cited),
the plan, the chosen papers, all cards (and rejected cards), the evidence map, draft + verify + final sentences, the
exported answer, and both judge readers' per-nugget and per-claim verdicts.

usage: .venv/bin/python scripts/v2_official_funnel.py --runs v2-dev34-r1h v2-dev34-r1h2 --qids PMT2_1 ... --out DIR
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def clip(s, n):
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--qids", nargs="+", required=True)
    ap.add_argument("--gold", default="eval/v2_final34_gold.jsonl")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.chdir(ROOT)
    os.makedirs(a.out, exist_ok=True)
    from medharness.index import pubmed
    ix = pubmed("data/index/pubmed")
    gold = {g["qid"]: g for g in map(json.loads, open(a.gold))}
    for run in a.runs:
        judged = json.load(open(f"runs/{run}/eval/judge_results.json"))
        answers = {json.loads(l)["metadata"]["info_need_id"]: json.loads(l) for l in open(f"runs/{run}/answers.jsonl")}
        for qid in a.qids:
            tr = json.load(open(f"runs/{run}/traces/{qid}.json"))
            g = gold[qid]
            cand = {c["key"]: (i, c) for i, c in enumerate(tr["candidates"])}
            r1 = {r["key"]: r for r in tr.get("reads", [])}
            fu = {r["key"]: r for r in (tr.get("followup") or {}).get("reads", [])}
            cards = tr["cards"]
            cited = {}
            for si, s in enumerate(tr["final"]):
                for cid in s["cards"]:
                    pk = next((c["paper_key"] for c in cards if c["id"] == cid), None)
                    cited.setdefault(pk, []).append(si)
            refs = []
            for pmid in g.get("pmids", []):
                d = ix.get("pmid", str(pmid)) or {}
                i, c = cand.get(str(pmid), (None, None))
                r = r1.get(str(pmid)) or fu.get(str(pmid))
                refs.append(dict(
                    pmid=pmid, in_corpus=bool(d), year=d.get("year"), title=d.get("title"),
                    pub_types=d.get("pub_types") or d.get("publication_types"),
                    candidate_index=i, in_top200=(i is not None and i < 200 and (c or {}).get("rrf", 0) > 0),
                    rrf=(c or {}).get("rrf"), ce=(c or {}).get("ce"), chosen=(c or {}).get("chosen"),
                    read=("round1" if str(pmid) in r1 else "followup" if str(pmid) in fu else None),
                    n_findings=len(((r or {}).get("out") or {}).get("findings", [])) if r else None,
                    cards=[c2["id"] for c2 in cards if c2["paper_key"] == str(pmid)],
                    cited_in_final_sentences=cited.get(str(pmid), [])))
            pk_title = {p["key"]: p["title"] for p in tr["packets"]}
            chosen = [dict(key=c["key"], ce=round(c["ce"], 2), year=c.get("year"), title=clip(c.get("title"), 140),
                           read=("round1" if c["key"] in r1 else "followup" if c["key"] in fu else None),
                           n_findings=len(((r1.get(c["key"]) or fu.get(c["key"]) or {}).get("out") or {}).get("findings", [])))
                      for c in tr["candidates"] if c.get("chosen")]
            chosen += [dict(key=k, ce=None, year=None, title=clip(pk_title.get(k), 140), read="followup",
                            n_findings=len((r.get("out") or {}).get("findings", [])))
                       for k, r in fu.items() if k not in {c["key"] for c in chosen}]
            jr = []
            for x in judged:
                if x["qid"] != qid:
                    continue
                u, v = x.get("u") or {}, x.get("v") or {}
                utext = {c["id"]: c for c in u.get("claims", [])}
                jr.append(dict(
                    reader=x["reader"],
                    nuggets=[dict(id=n["id"], status=n["status"], supported=n.get("supported"), missing=n.get("missing"))
                             for n in v.get("nuggets", [])],
                    claims=[dict(id=c["id"], text=clip((utext.get(c["id"]) or {}).get("text"), 260),
                                 sentences=(utext.get(c["id"]) or {}).get("sentences"), kind=(utext.get(c["id"]) or {}).get("kind"),
                                 matched=c.get("matched"), primary_correct=c.get("primary_correct"),
                                 supported_primary=c.get("supported_primary"), off_reference=c.get("off_reference"),
                                 contradicts=c.get("contradicts"), note=c.get("note"))
                            for c in v.get("claims", [])],
                    summary=v.get("summary")))
            out = dict(
                qid=qid, run=run, question=tr["question"],
                gold=dict(nuggets=g["nuggets"], conflicts=g.get("conflicts"), reference_pmids=g.get("pmids"), source=g.get("source")),
                reference_papers=refs,
                plan={k: tr["plan"].get(k) for k in ("question_type", "answer_shape", "facets", "entity_expansions", "queries", "year_min", "year_max")},
                n_candidates=len(tr["candidates"]), chosen_papers=chosen,
                cards=[dict(id=c["id"], paper=c["paper_key"], label=(c.get("study") or {}).get("label"), design=(c.get("study") or {}).get("design"),
                            facets=c.get("facets"), claim=clip(c["claim"], 320)) for c in cards],
                cards_rejected=[dict(id=c["id"], paper=c["paper_key"], claim=clip(c["claim"], 200), num_flags=c.get("num_flags")) for c in tr.get("cards_rejected", [])],
                map={k: tr["map"].get(k) for k in ("anchor_papers", "facet_status", "key_points", "conflicts", "missing", "followup_queries")},
                followup=dict(queries=(tr.get("followup") or {}).get("queries"), missing=(tr.get("followup") or {}).get("missing")) if tr.get("followup") else None,
                draft_verify=[dict(i=i, draft=s["text"], cards=s["cards"], verdict=(v or {}).get("verdict"), problems=clip((v or {}).get("problems"), 400),
                                   revised=(v or {}).get("revised")) for i, (s, v) in enumerate(zip(tr.get("draft") or [], tr.get("verify") or []))],
                final=[dict(i=i, text=s["text"], cards=s["cards"], action=s.get("verify_action"), revised_from=s.get("revised_from")) for i, s in enumerate(tr["final"])],
                exported_references=[dict(n=r["reference_id"], record=r["record_id"], excerpt=clip(r["ref_excerpt"], 1200)) for r in answers[qid]["references"]],
                judge=jr)
            path = os.path.join(a.out, f"{qid}.{run}.json")
            with open(path, "w") as fh:
                json.dump(out, fh, indent=1, ensure_ascii=False)
            print(path, f"refs={[(r['pmid'], r['candidate_index'], r['chosen'], r['read'], len(r['cards']), r['cited_in_final_sentences']) for r in refs]}")


if __name__ == "__main__":
    main()
