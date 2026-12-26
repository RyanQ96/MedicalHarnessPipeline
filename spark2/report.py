"""Self-contained English HTML report for v2 runs (scores, timing, per-question answers vs gold, judge notes).

  python -m spark2.report --runs runs/A runs/B ... --main runs/B --out docs/v2/report.html [--cold runs/X/cold_batch.json]
"""
import argparse
import html
import json
from pathlib import Path

CSS = """
body{font:14px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif;margin:24px auto;max-width:1180px;color:#1d2228;background:#ffffff;color-scheme:light;padding:0 16px}
h1{font-size:22px}h2{font-size:18px;margin-top:28px;border-bottom:1px solid #dde2e8;padding-bottom:4px}h3{font-size:15px}
table{border-collapse:collapse;margin:8px 0 14px;width:100%}th,td{border:1px solid #dde2e8;padding:4px 7px;text-align:left;vertical-align:top}
th{background:#f3f5f8;font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.good{background:#e7f6ec}.mid{background:#fff6dd}.bad{background:#fde8e8}
details{border:1px solid #dde2e8;border-radius:6px;margin:6px 0;padding:6px 10px}summary{cursor:pointer;font-weight:600}
.ans{background:#f8fafc;border-left:3px solid #4a7bd0;padding:6px 10px;margin:6px 0}
.ref{font-size:12px;color:#444;margin:2px 0}.tag{display:inline-block;padding:0 6px;border-radius:9px;font-size:11px;margin-right:4px}
.full{background:#cdebd6}.partial{background:#fbe7b5}.absent{background:#f6caca}.contradicted{background:#e3b6f0}
code,pre{font-family:SFMono-Regular,Menlo,monospace;font-size:12px}pre{background:#f6f8fa;padding:8px;overflow:auto}
.small{font-size:12px;color:#555}
"""


def esc(s):
    return html.escape(str(s if s is not None else ""))


def cls(v):
    return "good" if v >= 0.7 else ("mid" if v >= 0.4 else "bad")


STRATA = {}


def subsets(per_q):
    if STRATA:
        groups = {"All": list(per_q)}
        for q in per_q:
            st = STRATA.get(q) or ("official" if q.startswith("PMT2_") else "other")
            groups.setdefault(st, []).append(q)
        return {k: v for k, v in groups.items() if v}
    groups = {"All": list(per_q), "Clinical named-trial (dev)": [q for q in per_q if q.startswith("W12_EXT_01") or q in
              ("W16_EXT_03", "W14_EXT_11", "W17_EXT_07", "W14_EXT_01", "W17_EXT_02", "W12_EXT_11", "W16_EXT_06", "W12_EXT_01")],
              "Official SPARK samples": [q for q in per_q if q.startswith("PMT2_")]}
    other = [q for q in per_q if q not in groups["Clinical named-trial (dev)"] and q not in groups["Official SPARK samples"]]
    if other:
        groups["Held-out (never tuned on)"] = other
    return {k: v for k, v in groups.items() if v}


def macro(per_q, qs, key):
    vals = [per_q[q]["mean"].get(key) for q in qs]
    if not qs or any(v is None for v in vals):
        return None
    return sum(vals) / len(vals)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True)
    ap.add_argument("--main", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--cold", nargs="*", default=[])
    ap.add_argument("--notes", default="", help="markdown-ish text file with the iteration log")
    ap.add_argument("--gold", nargs="*", default=[], help="gold jsonl files; group scores by their stratum field")
    a = ap.parse_args()
    for g in a.gold:
        for line in open(g):
            if line.strip():
                row = json.loads(line)
                STRATA[row["qid"]] = row.get("stratum") or ("official" if row["qid"].startswith("PMT2_") else "other")
    out = []
    out.append(f"<!doctype html><html><head><meta charset='utf-8'><title>SPARK v2 evidence-card pipeline</title><style>{CSS}</style></head><body>")
    out.append("<h1>SPARK Task 2 · v2 evidence-card pipeline (single model, dev004)</h1>")
    out.append("<p class='small'>Branch <code>v2/evidence-cards</code>. One model for every runtime LLM stage: Qwen3.5-35B-A3B (FP8) served by SGLang 1.0.0, "
               "data-parallel replicas on shared H100s. Scores are local proxies: two independent strong LLM judges per answer (target-blind claim inventory, "
               "then reference matching and excerpt support), averaged; not the official evaluator.</p>")
    if a.notes and Path(a.notes).exists():
        out.append(Path(a.notes).read_text())
    # ---- score overview across runs
    out.append("<h2>Scores by run (macro over questions, two-judge mean where available)</h2>")
    out.append("<table><tr><th>run</th><th>subset</th><th>n</th><th>GNP</th><th>GNR</th><th>GNF1</th><th>excerpt GNF1</th><th>strict GNF1</th><th>semantic F1</th></tr>")
    for r in a.runs:
        sp = Path(r) / "eval" / "scores.json"
        if not sp.exists():
            continue
        s = json.loads(sp.read_text())["per_question"]
        for name, qs in subsets(s).items():
            vals = [macro(s, qs, k) for k in ("GNP", "GNR", "GNF1", "GNF1_excerpt", "GNF1_strict", "SNF1")]
            out.append(f"<tr><td>{esc(Path(r).name)}</td><td>{esc(name)}</td><td class='n'>{len(qs)}</td>" +
                       "".join(f"<td class='n {cls(v) if (i == 2 and v is not None) else ''}'>{'-' if v is None else f'{100*v:.1f}'}</td>"
                               for i, v in enumerate(vals)) + "</tr>")
    out.append("</table>")
    # ---- timing
    for c in a.cold:
        if Path(c).exists():
            cb = json.loads(Path(c).read_text())
            out.append("<h2>Cold-start batch timing</h2><table>" + "".join(
                f"<tr><th>{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in cb.items() if k != "usage") + "</table>")
            out.append(f"<p class='small'>LLM usage: {esc(cb.get('usage'))}</p>")
    main = Path(a.main)
    summ = json.loads((main / "summary.json").read_text())
    out.append("<h2>Per-stage cost (main run)</h2><table><tr><th>stage</th><th>calls</th><th>prompt tokens</th><th>completion tokens</th><th>request-seconds</th></tr>")
    for k, v in summ["usage"]["by_stage"].items():
        out.append(f"<tr><td>{esc(k)}</td><td class='n'>{v['calls']}</td><td class='n'>{v['prompt_tokens']}</td><td class='n'>{v['completion_tokens']}</td><td class='n'>{v['seconds']}</td></tr>")
    out.append(f"</table><p class='small'>Batch wall {summ['batch_wall_s']} s for {summ['questions']} questions "
               f"({summ['batch_wall_per_question_s']} s/question amortized, warm server); mean single-question latency {summ['latency_mean_s']} s "
               f"under {summ['concurrency']} concurrent questions. Provenance: {esc(summ.get('provenance'))}</p>")
    # ---- per question
    scores = json.loads((main / "eval" / "scores.json").read_text())["per_question"] if (main / "eval" / "scores.json").exists() else {}
    judges = json.loads((main / "eval" / "judge_results.json").read_text()) if (main / "eval" / "judge_results.json").exists() else []
    out.append("<h2>Per-question results (main run)</h2>")
    out.append("<table><tr><th>question</th><th>GNP</th><th>GNR</th><th>GNF1</th><th>strict</th><th>judge spread</th><th>latency s</th><th>calls</th><th>tokens in/out</th></tr>")
    rows = {json.loads(l)["metadata"]["info_need_id"]: json.loads(l) for l in open(main / "answers.jsonl")}
    for qid in rows:
        trp = main / "traces" / f"{qid}.json"
        tr = json.loads(trp.read_text()) if trp.exists() else {}
        u = tr.get("usage", {})
        m = scores.get(qid, {}).get("mean", {})
        lat = summ["latency_s"].get(qid, "")
        if m:
            out.append(f"<tr><td><a href='#{esc(qid)}'>{esc(qid)}</a></td>" + "".join(
                f"<td class='n {cls(m[k]) if k == 'GNF1' else ''}'>{100*m[k]:.1f}</td>" for k in ("GNP", "GNR", "GNF1", "GNF1_strict")) +
                f"<td class='n'>{100*scores[qid]['spread_GNF1']:.1f}</td><td class='n'>{lat}</td><td class='n'>{u.get('calls','')}</td>"
                f"<td class='n'>{u.get('prompt_tokens','')}/{u.get('completion_tokens','')}</td></tr>")
    out.append("</table>")
    for qid, row in rows.items():
        out.append(f"<details id='{esc(qid)}'><summary>{esc(qid)} · {esc(row['metadata']['info_need'][:150])}</summary>")
        out.append(f"<p><b>Question.</b> {esc(row['metadata']['info_need'])}</p>")
        out.append(f"<div class='ans'>{esc(row['response_str'].split(chr(10) + 'References')[0])}</div>")
        for ref in row["references"]:
            out.append(f"<div class='ref'>[{esc(ref['reference_id'])}] {esc(ref.get('record_id'))} — <i>{esc(ref['ref_excerpt'][:600])}</i></div>")
        pk = main / "eval" / "packets" / f"{qid}.json"
        if pk.exists():
            p = json.loads(pk.read_text())
            js = [j for j in judges if j["qid"] == qid]
            status = {}
            for j in js:
                for n in j["v"]["nuggets"]:
                    status.setdefault(n["id"], []).append((n["status"], n.get("supported"), n.get("missing", "")))
            out.append("<h3>Reference nuggets (judge status per reader)</h3><ul>")
            for n in p["reference_nuggets"]:
                tags = "".join(f"<span class='tag {st}'>{st}{'' if sup else ' · unsupported'}</span>" for st, sup, _ in status.get(n["id"], []))
                miss = "; ".join(x for _, _, x in status.get(n["id"], []) if x)
                out.append(f"<li>{tags}<b>{esc(n['id'])}</b> {esc(n['text'])}" + (f" <span class='small'>— {esc(miss)}</span>" if miss else "") + "</li>")
            out.append("</ul>")
            for j in js:
                out.append(f"<p class='small'><b>Judge {esc(j['reader'])}:</b> {esc(j['v'].get('summary'))}</p>")
        out.append("</details>")
    out.append("</body></html>")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text("\n".join(out))
    print("wrote", a.out)


if __name__ == "__main__":
    main()
