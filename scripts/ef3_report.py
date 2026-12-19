"""Generate an offline evidence inspector from four matched development probes."""
from argparse import ArgumentParser
from collections import Counter
from html import escape
import json
from pathlib import Path

from medharness.cli import load_config
from medharness.evaluate import digest
from scripts.w9_support import LABELS, SUPPORT, material


IDS = ("W17_EXT_01", "W17_EXT_11", "EF2_EXT_03", "EF2_EXT_06")
ARMS = {"X": "Source extract", "L": "Late writing"}


def load(path):
    return json.loads(path.read_bytes())


def panel(traces, support, cfg):
    """Validate the comparison before rendering anything from the input."""
    raw, late = traces["X"], traces["L"]
    qid = raw["qid"]
    if any(raw[k] != late[k] for k in ("qid", "question", "requirements", "gaps", "verified")):
        raise ValueError(f"Unequal finding pools or requirements in {qid}")
    gaps = raw["gaps"]
    if (Counter(g["requirement"] for g in gaps) != Counter(raw["requirements"])
            or any(set(g["ids"]) - raw["verified"].keys() for g in gaps)):
        raise ValueError(f"Untraceable requirements in {qid}")

    events, stats = {}, dict(requirements=len(gaps), unlinked=sum(not g["ids"] for g in gaps),
                             findings=len(raw["verified"]), empty=int(not raw["verified"]))
    if bool(raw["verified"]) != any(e["stage"] == "late_write" for e in late["events"]):
        raise ValueError(f"Unexpected writing step in {qid}")
    for a, t in traces.items():
        events[a] = [e for e in t["events"] if e["stage"] == "late_sentence"]
        if [e["finding_id"] for e in events[a]] != list(raw["verified"]):
            raise ValueError(f"Unexpected finding order in {qid}/{a}")
        cost = t["cost"]
        stats[a] = dict(tokens=cost["prompt_tokens"] + cost["completion_tokens"],
                        sentences=len(t["answer"]), full=0, overreach=0)
        if stats[a]["sentences"] != stats["findings"]:
            raise ValueError(f"Unmatched sentences in {qid}/{a}")
        for e, row, code in zip(events[a], t["answer"], support["inputs"][a][qid], strict=True):
            finding = raw["verified"][e["finding_id"]]
            ids = [finding["result"], *finding["context"]]
            if (finding["status"] != "verified" or row != e["result"] or row["spans"] != ids
                    or any(t["spans"][sid]["key"] != finding["key"]
                           or t["spans"][sid]["text"] != raw["spans"][sid]["text"] for sid in ids)):
                raise ValueError(f"Unmatched evidence in {qid}/{a}")
            action = e["action"]
            changed = row["text"] != raw["spans"][ids[0]]["text"]
            if (action not in (("extract",) if a == "X" else ("unchanged", "rewrite", "fallback"))
                    or (action == "rewrite") != changed):
                raise ValueError(f"Incorrect action in {qid}/{a}")
            if digest([cfg, SUPPORT, LABELS, material(t, row)]) != code:
                raise ValueError(f"Stale support screen in {qid}/{a}")
            review = support["reviews"][code]["result"]
            if review["support"] not in LABELS or type(review["overreach"]) is not bool:
                raise ValueError(f"Missing support review in {qid}/{a}")
            e["screen"] = review
            stats[a]["full"] += review["support"] == "full"
            stats[a]["overreach"] += review["overreach"]
    for action in ("rewrite", "fallback", "unchanged"):
        stats[action] = sum(e["action"] == action for e in events["L"])
    return stats, events


def summary_cards(s):
    def card(label, value, note):
        return f"<div><small>{label}</small><strong>{value}</strong><span>{note}</span></div>"
    cards = [card("Planner requests", s["requirements"], f'{s["unlinked"]} without a verified finding')]
    for a, name in ARMS.items():
        x = s[a]
        value = f'{x["full"]}/{x["sentences"]}' if x["sentences"] else "—"
        cards.append(card(f"{a} · {name} · full support", value,
                          f'{x["tokens"]:,} tokens · {x["overreach"]} overreach flags'))
    cards.append(card("Accepted rewrites", s["rewrite"],
                      f'{s["fallback"]} fallbacks · {s["unchanged"]} unchanged'))
    return '<div class="cards">' + "".join(cards) + '</div>'


def sentence(a, event):
    r = event["screen"]
    cls = "caution" if r["support"] != "full" or r["overreach"] else "ok"
    tag = r["support"] + (" · overreach" if r["overreach"] else "")
    details = ""
    if event["action"] == "fallback":
        why = ", ".join(event.get("flags", [])) or event.get("reason") or "Not recorded"
        proposal = event.get("proposal") or "No proposal returned."
        details = (f'<details><summary>Why the extract was retained</summary><p>{escape(why)}</p>'
                   f'<small>Rejected wording</small><p>{escape(proposal)}</p></details>')
        if event["reason"] == "guard":
            details = '<p class="note">Rule check failed. The model verification step was skipped.</p>' + details
    return (f'<div><small>{a} · {ARMS[a]} · {escape(event["action"])}</small>'
            f'<p>{escape(event["result"]["text"])}</p><b class="{cls}">{escape(tag)}</b>'
            f'<p class="note">{escape(r["reason"])}</p>{details}</div>')


def finding(t, name, f, x, late):
    sources = []
    for sid in [f["result"], *f["context"]]:
        role = ["Result" if sid == f["result"] else "Context"]
        role.extend(k.replace("_", " ") for k, ids in f.get("roles", {}).items() if sid in ids)
        label = " · ".join(role)
        sources.append(f'<small>{escape(label)} · {escape(sid)}</small><p>{escape(t["spans"][sid]["text"])}</p>')
    missing = ", ".join(k.replace("_", " ") for k in f.get("absent", []))
    slots = f'<p class="note">Fields left unknown · {escape(missing)}</p>' if missing else ""
    key = f["key"]
    title = t.get("docs", {}).get(key, {}).get("title") or ""
    return (f'<article data-id="{escape(name)}"><h3>{escape(name)} · Report {escape(key)}</h3>'
            f'<p class="note">{escape(title)}</p><p>{escape(" · ".join(f["requirements"]))}</p>'
            f'<div class="columns">{sentence("X", x)}{sentence("L", late)}</div>'
            f'<details><summary>Result and context · {len(sources)} source lines</summary>'
            + "".join(sources) + "</details>" + slots + "</article>")


def acquisition(t, audit=False):
    """Keep raw proposals separate from the subset that passed validation."""
    rounds = []
    phase = "Initial"
    for e in t["events"]:
        if e["stage"] == "resolve_gap":
            phase = "Follow-up"
            count = sum(not g["ids"] for g in e["initial"])
            rounds.append(f'<p>{count} requests still lacked a link. The system reread {len(e["reread"])} '
                          f'reports and checked {len(e["reranked"])} more from the pool.</p>')
        if audit and e["stage"] == "pool_abstention":
            rounds.append(f'<p><b class="caution">{phase} · Report {escape(e["key"])} skipped</b> '
                          f'{escape(e["reason"])}</p>')
        if e["stage"] != "evidence_ids":
            continue
        lines = dict(enumerate(e["sources"], 1))
        rows = (e.get("response") or {}).get("rows", [])
        label = phase
        if audit:
            keys = {t["spans"][i]["key"] for i in lines.values()}
            if len(keys) != 1:
                raise ValueError("Expected a single report per read")
            label += " · Report " + escape(keys.pop())
        rounds.append(f'<details><summary>{label} selection · {len(lines)} input lines · '
                      f'{len(rows)} proposals</summary>')
        if audit:
            rounds.append("<details><summary>All input lines</summary>")
            for sid in lines.values():
                rounds.append(f'<small>{escape(sid)}</small><p>{escape(t["spans"][sid]["text"])}</p>')
            rounds.append("</details>")
        for row in rows:
            if (not isinstance(row, dict) or type(row.get("result")) is not int
                    or not isinstance(row.get("context"), list)
                    or not all(type(i) is int for i in row["context"])
                    or not isinstance(row.get("requirements"), list)):
                rounds.append(f'<p>Raw proposal · {escape(json.dumps(row, ensure_ascii=False))}</p>')
                continue
            indices = [row["result"], *row["context"]]
            refs = [lines.get(i) for i in indices]
            req = ", ".join(str(i) for i in row["requirements"]) or "none"
            issue = ""
            if not row["requirements"]:
                issue = " · Missing request ID"
            elif None in refs:
                issue = " · Invalid source ID"
            elif len({t["spans"][i]["key"] for i in refs}) > 1:
                issue = " · Mixed reports"
            rounds.append(f'<p><b>Requests {escape(req)}{issue}</b></p>')
            for index, ref in enumerate(refs):
                if ref:
                    kind = "Context" if index else "Result"
                    rounds.append(f'<small>{kind} · {escape(ref)}</small><p>{escape(t["spans"][ref]["text"])}</p>')
        rounds.append('</details>')
    return "".join(rounds)


def assessment(t):
    items = []
    for event in t["events"]:
        step = event["stage"]
        if step not in ("bind_finding", "finding_scope"):
            continue
        response = event["response"] or {}
        source = escape(event["sources"][0])
        if step == "bind_finding":
            verdict = "bound" if response.get("bound") else "unbound"
            items.append(f'<p><b>{source}</b> Blind check · {verdict}</p>')
        else:
            req = ", ".join(map(str, response.get("relevant", []))) or "none"
            verdict = "mismatch" if response.get("mismatch") else "no mismatch flagged"
            items.append(f'<p>Question scope · {verdict} · Linked requests {escape(req)}</p>')
    return ('<h3>Checks before writing</h3>' + ("".join(items) or "<p>No proposed finding reached verification.</p>"))


def case(t, s, events, note=""):
    requests, findings = [], []
    for g in t["gaps"]:
        state = "ok" if g["ids"] else "caution"
        links = " ".join(f'<button data-go="{escape(v)}">{escape(v)} ↘</button>' for v in g["ids"])
        requests.append(f'<li><b class="{state}">{escape(g["status"])}</b> {escape(g["requirement"])} {links}'
                        f'<small>Next action · {escape(g["next_action"])}</small></li>')
    for (name, f), x, l in zip(t["verified"].items(), events["X"], events["L"], strict=True):
        findings.append(finding(t, name, f, x, l))
    skip = ('<p><b class="caution">Empty answer in X and L</b> No finding passed. '
            'Late writing and both sentence screens were skipped.</p>') if s["empty"] else ""
    warning = (f'<article><b class="caution">Post-run review</b><p>{escape(note)}</p></article>' if note else "")
    return (f'<section hidden><h2>{escape(t["qid"])}</h2><p>{escape(t["question"])}</p>'
            + warning + skip + summary_cards(s) + '<h3>Scientific requirements</h3><ol>' + "".join(requests)
            + '</ol><h3>Evidence selection</h3><p class="note">These are raw proposals. Request numbers refer to the list above. '
            'Only the verified findings below reach the writers.</p>' + acquisition(t, bool(note))
            + (assessment(t) if note else '') + '<h3>Verified findings</h3>'
            + ("".join(findings) or "<p>No verified findings were available to either writer.</p>") + "</section>")


def build(root, ids=IDS, notes=None):
    if notes is not None and set(notes) != set(ids):
        raise ValueError("Expected one post-run note per question")
    cfg = load_config("configs/judge_v2.toml")["llm"]
    support = load(root / "support.json")
    if (not ids or len(set(ids)) != len(ids) or any(Path(i).name != i for i in ids)
            or support["model"] != cfg["model"] or any(set(support["inputs"][a]) != set(ids) for a in ARMS)):
        raise ValueError("Expected matched development probes and the recorded support model")
    rows, pages = {}, []
    for qid in ids:
        traces = {a: load(root / "run" / a / "traces" / f"{qid}.json") for a in ARMS}
        if traces["X"]["qid"] != qid:
            raise ValueError("Trace name does not match question")
        rows[qid], events = panel(traces, support, cfg)
        pages.append(case(traces["X"], rows[qid], events, (notes or {}).get(qid, "")))
    totals = {k: sum(r[k] for r in rows.values()) for k in rows[qid] if k not in ARMS}
    for a in ARMS:
        totals[a] = {k: sum(r[a][k] for r in rows.values()) for k in rows[qid][a]}
    options = "".join(f'<option value="{i}">{escape(q)}</option>' for i, q in enumerate(ids))
    intro = (f'{len(rows)} development probes · {totals["empty"]} empty in both versions · '
             f'Sentence screen by {escape(support["model"])}')
    if notes:
        intro += ('</p><p>Each request to the reader contains one paper. An explicit pooling cue in the title '
                  'or abstract excludes the report unless the question requests pooling. Each accepted link '
                  'can stop a follow-up read. The review notes below were added after the run and do not '
                  'enter generation or scoring.')
    html = PAGE.replace("@RUN@", escape(root.name.upper())).replace("@INTRO@", intro)
    html = html.replace("@TOTALS@", summary_cards(totals))
    html = html.replace("@OPTIONS@", options).replace("@CASES@", "".join(pages))
    return dict(model=support["model"], rows=rows, totals=totals), html


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>@RUN@ · Evidence before writing</title>
<style>
*{box-sizing:border-box;min-width:0}
body{margin:0;background:#f3f5f2;color:#152f38;font:16px/1.52 system-ui,sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
header{background:#112e36;color:white;padding:.9rem 0;font-weight:700}
main,header div{width:min(1120px,94%);margin:auto}
main{padding:1rem 0 4rem}
h1{font:500 clamp(2rem,4.5vw,3.5rem)/1.12 Georgia,serif;letter-spacing:-.035em;margin:1.4rem 0 .7rem}
h2,h3{margin:.75rem 0 .35rem}
p{margin:.5rem 0 .8rem}
small,.note,.cards span{display:block;color:#4d646b;font-size:.875rem}
.cards,.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.7rem;margin:1rem 0}
.cards{grid-template-columns:repeat(4,minmax(0,1fr))}
.cards div,article,ol{background:white;border:1px solid #d3ddd9;border-radius:14px;padding:1rem}
strong{font-size:1.8rem;color:#00695c}
nav{display:flex;align-items:center;justify-content:center;gap:.4rem;flex-wrap:wrap;background:#112e36;color:white;padding:.9rem;border-radius:12px;margin-top:1.6rem}
select,button{cursor:pointer;font:inherit;border-radius:8px;color:#112e36;background:white;padding:.4rem .7rem;border:1px solid #b9cbca;max-width:100%}
li{margin:0 0 .55rem;list-style-position:inside}
li+li{padding-top:.7rem;border-top:1px solid #d3ddd9}
li small{margin-top:.3rem}
li button{padding:.14rem .45rem;font-size:.84rem}
button:hover,select:hover{background:#e3f2ed}
button:focus-visible,select:focus-visible,article:focus,summary:focus-visible{outline:3px solid #bd7124;outline-offset:2px}
b{font-size:.85rem;padding:.16rem .4rem;border-radius:6px;display:inline-block}
.ok{color:#00695c;background:#e3f2ed}
.caution{color:#963f24;background:#ffede1}
article{scroll-margin:1rem;margin:.7rem auto}
article h3{margin-top:0}
.columns>div{background:#f5f8f7;padding:1rem;border-radius:10px}
summary{cursor:pointer;color:#00695c;font-weight:600;margin:.65rem 0}
details{padding:.25rem 0}
@media(max-width:840px){.cards{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:640px){.columns{grid-template-columns:1fr}nav label{width:100%;text-align:center}}
@media(max-width:420px){.cards div,article,ol,.columns>div{padding:.7rem}nav{padding:.5rem}nav button{font-size:.9rem;padding:.35rem .45rem}}
</style></head><body><header><div>MedHarness · Evidence first / @RUN@ · Private study</div></header>
<main><h1>What changes when writing comes last?</h1>
<p>@INTRO@</p><p>Both versions use the same verified evidence. X quotes each result.
L attempts a self-contained sentence and keeps the extract if an edit fails its checks.</p>
@TOTALS@
<p class="note">The support screen checks each sentence against its own excerpts. Empty answers contribute no sentences. An unresolved request has no linked finding.
A link identifies a candidate and may answer only part of a request. The probes have no reference scores or competition ranking.
Token counts come from each path and exclude the offline support screen.</p>
<p>An apparently supported sentence may still refer to the wrong study or a pooled analysis. Inspect study identity separately.</p>
<nav aria-label="Probe selector"><label for="qid">Explore a probe</label>
<button data-step="-1" aria-label="Previous probe">←</button><select id="qid">@OPTIONS@</select>
<button data-step="1" aria-label="Next probe">→</button></nav>
<div aria-live="polite">@CASES@</div></main>
<script>
const pages=Array.from(document.querySelectorAll("section")), pick=document.querySelector("#qid");
function show(i){
 pick.selectedIndex=(i+pages.length)%pages.length;
 pages.forEach((p,n)=>p.hidden=n!==pick.selectedIndex);
}
pick.onchange=()=>show(pick.selectedIndex);
for(const b of document.querySelectorAll("button[data-step]"))b.onclick=()=>show(pick.selectedIndex+Number(b.dataset.step));
for(const b of document.querySelectorAll("button[data-go]"))b.onclick=()=>{
 const item=Array.from(pages[pick.selectedIndex].querySelectorAll("article")).find(x=>x.dataset.id===b.dataset.go);
 item.tabIndex=-1; item.focus({preventScroll:true}); item.scrollIntoView({block:"start"});
};
show(0);
</script></body></html>
"""


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--ids", nargs="+", default=IDS, help="Ordered question IDs for a matched run")
    p.add_argument("--root", type=Path, default=Path("data/ef3"))
    p.add_argument("--summary", type=Path, default=Path("docs/results/ef3/summary.json"))
    p.add_argument("--out", type=Path, default=Path("data/ef3/study.html"))
    p.add_argument("--review", type=Path, help="Post-run notes for the separate-report study")
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    report, html = build(args.root, args.ids, load(args.review) if args.review else None)
    for path, text in ((args.out, html), (args.summary, json.dumps(report, indent=2) + "\n")):
        if args.check:
            if path.read_text() != text:
                raise ValueError(f"Stale file {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    print(json.dumps(report["totals"]))


if __name__ == "__main__":
    main()
