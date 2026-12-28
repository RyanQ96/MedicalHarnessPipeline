"""Offline evaluation support: build per-question judge packets and aggregate judge verdicts.

  python -m spark2.evalpack build --run runs/X --gold eval/a_gold.jsonl [...]  -> runs/X/eval/packets/<qid>.json
  python -m spark2.evalpack aggregate --run runs/X [--judges eval/judge_*.json]  -> runs/X/eval/scores.json

Metric definitions follow the SPARK Task 2 guideline (Grounded Nugget Precision/Recall/F1):
  GNP = answer nuggets that are correct (match a reference nugget) AND supported by the cited excerpts / answer nuggets
  GNR = reference nuggets covered by the answer with supporting excerpts / reference nuggets
Semantic (ungrounded) variants drop the support requirement. Macro averages are over questions.
"""
import argparse
import json
from pathlib import Path


def load_gold(paths):
    gold = {}
    for p in paths:
        for line in open(p, encoding="utf-8"):
            if line.strip():
                g = json.loads(line)
                gold[g.get("qid") or g.get("info_need_id")] = g
    return gold


def official_answers(root=Path(__file__).resolve().parent.parent / "docs/questions/SPARK"):
    """Official SPARK sample responses (demo questions only), without the reference list."""
    import re
    out = {}
    for f in sorted(root.glob("PMT2_?.md")):
        t = f.read_text()
        m = re.search(r"## Official SPARK response\s*\n\s*>\s*(.*?)(?:<br>References|\n\n)", t, re.S)
        if m:
            txt = re.sub(r"\\\[(\d+)\\\]", r"[\1]", m.group(1)).replace("<br>", " ").strip()
            out[f.stem] = txt
    return out


def build(run, gold_paths):
    run = Path(run)
    gold = load_gold(gold_paths)
    official = official_answers()
    outdir = run / "eval" / "packets"
    outdir.mkdir(parents=True, exist_ok=True)
    udir = run / "eval" / "packets_u"
    udir.mkdir(parents=True, exist_ok=True)
    n = 0
    for line in open(run / "answers.jsonl", encoding="utf-8"):
        row = json.loads(line)
        qid = row["metadata"]["info_need_id"]
        if qid not in gold:
            continue
        g = gold[qid]
        refs = {str(r["reference_id"]): r for r in row["references"]}
        sents = []
        for i, e in enumerate(row["sentences"], 1):
            (name, s), = e.items()
            sents.append(dict(index=i, text=s["text"], citations=[str(c) for c in s["supported_citations"]]))
        packet = dict(
            qid=qid, question=row["metadata"]["info_need"],
            reference_nuggets=[dict(id=x["id"], text=x["text"], importance=x.get("importance"),
                                    key_elements=x.get("key_elements"), source_pmid=x.get("source_pmid"),
                                    source_span=x.get("source_span")) for x in g["nuggets"]],
            reference_conflicts=g.get("conflicts", []),
            reference_answer=official.get(qid) or g.get("reference_answer", ""),  # official samples, else authored sets (OS)
            answer_text=row["response_str"].split("\nReferences\n")[0],
            answer_sentences=sents,
            references={k: dict(record_id=v.get("record_id") or v.get("citation"), excerpt=v["ref_excerpt"]) for k, v in refs.items()},
        )
        (outdir / f"{qid}.json").write_text(json.dumps(packet, ensure_ascii=False, indent=1))
        upacket = dict(qid=qid, question=packet["question"],
                       answer_sentences=[dict(index=x["index"], text=x["text"]) for x in sents])
        (udir / f"{qid}.json").write_text(json.dumps(upacket, ensure_ascii=False, indent=1))
        n += 1
    print(f"wrote {n} packets to {outdir}")


def _prf(p_num, p_den, r_num, r_den):
    p = p_num / p_den if p_den else 0.0
    r = r_num / r_den if r_den else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def score_two_stage(u, v, n_gold, vital_ids=()):
    """u: target-blind inventory {claims:[{id,duplicate_of,...}]}; v: match+support verdict."""
    roots = [c["id"] for c in u.get("claims", []) if not c.get("duplicate_of")]
    vc = {c["id"]: c for c in v.get("claims", [])}
    C = len(roots)
    prim = sum(1 for c in roots if vc.get(c, {}).get("primary_correct") and vc.get(c, {}).get("supported_primary"))
    strict = sum(1 for c in roots if vc.get(c, {}).get("strict_correct") and vc.get(c, {}).get("supported_strict"))
    has_ex = all("supported_excerpt" in vc.get(c, {}) for c in roots) if roots else False
    excerpt = sum(1 for c in roots if vc.get(c, {}).get("primary_correct") and vc.get(c, {}).get("supported_excerpt"))
    sem_p = sum(1 for c in roots if vc.get(c, {}).get("primary_correct"))
    unsup = sum(1 for c in roots if not vc.get(c, {}).get("supported_primary"))
    off = sum(1 for c in roots if vc.get(c, {}).get("off_reference"))
    ns = {n["id"]: n for n in v.get("nuggets", [])}
    full = [k for k, n in ns.items() if n.get("status") == "full"]
    full_sup = [k for k in full if ns[k].get("supported")]
    full_sup_strict = [k for k in full if ns[k].get("supported_strict")]
    full_sup_ex = [k for k in full if ns[k].get("supported_excerpt")]
    partial = [k for k, n in ns.items() if n.get("status") == "partial"]
    N = n_gold
    gp, gr, gf = _prf(prim, C, len(full_sup), N)
    sp, sr, sf = _prf(strict, C, len(full_sup_strict), N)
    mp, mr, mf = _prf(sem_p, C, len(full), N)
    ep, er, ef = _prf(excerpt, C, len(full_sup_ex), N) if has_ex else (None, None, None)
    vital = [k for k in vital_ids]
    return dict(claims=C, GNP=gp, GNR=gr, GNF1=gf, GNP_strict=sp, GNR_strict=sr, GNF1_strict=sf,
                SNP=mp, SNR=mr, SNF1=mf, GNP_excerpt=ep, GNR_excerpt=er, GNF1_excerpt=ef, GNR_partial=(len(full_sup) + 0.5 * len(partial)) / N if N else 0.0,
                GNR_vital=(sum(1 for k in vital if k in full_sup) / len(vital)) if vital else None,
                unsupported_claims=unsup, off_reference_claims=off, gold=N, gold_full=len(full), gold_grounded=len(full_sup),
                conflicts=[c for c in v.get("conflicts", [])], spurious_conflicts=len(v.get("spurious_conflict_claims", [])))


def aggregate_two_stage(run, results_json):
    """results_json: list of {qid, reader, u, v} returned by the judge workflow."""
    run = Path(run)
    data = json.loads(Path(results_json).read_text())
    per_q = {}
    for item in data:
        if not item or item.get("error") or not item.get("u") or not item.get("v"):
            continue
        qid = item["qid"]
        pk = json.loads((run / "eval" / "packets" / f"{qid}.json").read_text())
        vital = [n["id"] for n in pk["reference_nuggets"] if n.get("importance") == "vital"]
        sc = score_two_stage(item["u"], item["v"], len(pk["reference_nuggets"]), vital)
        per_q.setdefault(qid, []).append(dict(reader=item.get("reader"), **sc))
    keys = ("GNP", "GNR", "GNF1", "GNP_strict", "GNR_strict", "GNF1_strict", "SNP", "SNR", "SNF1", "GNR_partial",
            "GNP_excerpt", "GNR_excerpt", "GNF1_excerpt")
    rows = {}
    for qid, js in per_q.items():
        mean = {k: (sum(j[k] for j in js) / len(js)) if all(j.get(k) is not None for j in js) else None for k in keys}
        rows[qid] = dict(readers=js, mean=mean, spread_GNF1=max(j["GNF1"] for j in js) - min(j["GNF1"] for j in js))
    macro = {k: (sum(r["mean"][k] for r in rows.values()) / max(1, len(rows)))
             if rows and all(r["mean"][k] is not None for r in rows.values()) else None for k in keys}
    out = dict(questions=len(rows), macro=macro, per_question=rows)
    (run / "eval" / "scores.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(dict(questions=len(rows), macro={k: (round(100 * v, 1) if v is not None else None) for k, v in macro.items()}), indent=1))
    for qid in sorted(rows):
        r = rows[qid]; m = r["mean"]
        print(f"{qid:12s} GNP {100*m['GNP']:5.1f} GNR {100*m['GNR']:5.1f} GNF1 {100*m['GNF1']:5.1f} | strict F1 {100*m['GNF1_strict']:5.1f}"
              f" | semF1 {100*m['SNF1']:5.1f} | claims {[j['claims'] for j in r['readers']]} | spread {100*r['spread_GNF1']:4.1f}")
    return out


def score_verdict(v, n_gold):
    """v: judge output for one question (see JUDGE schema in the workflow)."""
    an = v.get("answer_nuggets", [])
    gn = {x["id"]: x for x in v.get("reference_coverage", [])}
    a_total = len(an)
    a_correct = sum(1 for x in an if x.get("correct"))
    a_grounded = sum(1 for x in an if x.get("correct") and x.get("supported"))
    g_cov = sum(1 for x in gn.values() if x.get("covered"))
    g_grounded = sum(1 for x in gn.values() if x.get("covered") and x.get("supported"))
    gp, gr, gf = _prf(a_grounded, a_total, g_grounded, n_gold)
    sp, sr, sf = _prf(a_correct, a_total, g_cov, n_gold)
    return dict(answer_nuggets=a_total, correct=a_correct, grounded_correct=a_grounded, gold=n_gold,
                gold_covered=g_cov, gold_grounded=g_grounded, GNP=gp, GNR=gr, GNF1=gf, SNP=sp, SNR=sr, SNF1=sf,
                unsupported_answer_nuggets=sum(1 for x in an if not x.get("supported")))


def aggregate(run, judge_files):
    run = Path(run)
    per_q = {}
    for jf in judge_files:
        data = json.loads(Path(jf).read_text())
        for item in data:
            if not item or item.get("error"):
                continue
            qid = item["qid"]
            pk = json.loads((run / "eval" / "packets" / f"{qid}.json").read_text())
            s = score_verdict(item["verdict"], len(pk["reference_nuggets"]))
            per_q.setdefault(qid, []).append(dict(judge=item.get("judge", jf), **s))
    rows = {}
    for qid, js in per_q.items():
        avg = {k: sum(j[k] for j in js) / len(js) for k in ("GNP", "GNR", "GNF1", "SNP", "SNR", "SNF1")}
        spread = {k: max(j[k] for j in js) - min(j[k] for j in js) for k in ("GNF1",)}
        rows[qid] = dict(judges=js, mean=avg, spread=spread)
    macro = {k: sum(r["mean"][k] for r in rows.values()) / max(1, len(rows)) for k in ("GNP", "GNR", "GNF1", "SNP", "SNR", "SNF1")}
    out = dict(questions=len(rows), macro=macro, per_question=rows)
    (run / "eval").mkdir(exist_ok=True)
    (run / "eval" / "scores.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(dict(questions=len(rows), macro={k: (round(100 * v, 1) if v is not None else None) for k, v in macro.items()}), indent=1))
    for qid, r in sorted(rows.items()):
        m = r["mean"]
        print(f"{qid:14s} GNP {100*m['GNP']:5.1f} GNR {100*m['GNR']:5.1f} GNF1 {100*m['GNF1']:5.1f} | "
              f"SNF1 {100*m['SNF1']:5.1f} | spread {100*r['spread']['GNF1']:4.1f} | judges {len(r['judges'])}")
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("--run", required=True); b.add_argument("--gold", nargs="+", required=True)
    g = sub.add_parser("aggregate"); g.add_argument("--run", required=True); g.add_argument("--judges", nargs="+", required=True)
    t = sub.add_parser("aggregate2"); t.add_argument("--run", required=True); t.add_argument("--results", required=True)
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.run, a.gold)
    elif a.cmd == "aggregate2":
        aggregate_two_stage(a.run, a.results)
    else:
        aggregate(a.run, a.judges)


if __name__ == "__main__":
    main()
