"""Render a self-contained EF4A case explorer from the frozen records."""
import argparse
from collections import Counter, defaultdict
from html import escape
import json
from pathlib import Path

from scripts import ef4a_score as score

CATEGORIES = {"correct": "Complete evidence", "near": "Near miss", "missing": "Missing evidence"}


def badge(state, expected=None):
    tone = ("ok" if expected == state else "error") if expected else "neutral"
    return f'<span class="badge {tone}">{escape(state)}</span>'


def proof(loc, lines, quote="", line=0):
    """Keep a rejected model suggestion visually distinct from a verified substring."""
    if loc:
        sid, start, end = loc["source"], loc["start"], loc["end"]
        if sid not in lines or not (0 <= start < end <= len(lines[sid])) or lines[sid][start:end] != loc["quote"]:
            raise ValueError("Invalid quote offsets")
        label = f'{sid.replace("line", "Line ")} · [{start}, {end})'
        return f'<small>{label}</small><q>{escape(loc["quote"])}</q>'
    if quote:
        return (f'<div class="warning">Unverified model text · proposed line {int(line)}'
                f'<p>{escape(quote)}</p></div>')
    return '<small>No source quote supplied</small>'


def field_table(edge, lines):
    raw = edge["calls"][0]["response"]
    checks = []
    for i, f in enumerate(edge["fields"], 1):
        proposed = next((v for v in raw["slots"] if v["slot"] == i), {})
        slot = f["slot"]
        change = (f'<small>Model proposed {escape(str(f["proposed"]))}</small>'
                  if f["proposed"] != f["status"] else "")
        quote = proof(f["proof"], lines, proposed.get("quote"), proposed.get("line"))
        checks.append(f'<li><div><small>{escape(slot["field"])}</small>{escape(slot["phrase"])}</div>'
                      f'<div>{badge(f["status"])}{change}</div><div>{quote}</div></li>')
    anchor = proof(edge["anchor"], lines, raw.get("anchor"), 1)
    joint = escape(str(raw.get("joint")))
    return ('<ul class="checks">' + "".join(checks) + '</ul>'
            f'<p><b>Joint judgment from model · {joint}</b></p>{anchor}'
            '<small>The check accepts a joint judgment only with an exact quote from line 1.</small>')


def edge_detail(edge, lines, shadow=False):
    fields = field_table(edge, lines)
    name = "Shadow" if shadow else "B"
    state = edge["shadow"] if shadow else edge["B"]
    missing = [f["slot"]["field"] for f in edge["fields"] if f["status"] == "UNKNOWN"]
    why = []
    if state == "UNKNOWN":
        if missing:
            why.append("Unresolved fields include " + ", ".join(missing) + ".")
        if not edge["anchor"]:
            why.append("No exact result anchor was accepted.")
        if edge.get("discontinuous"):
            why.append("A discontinuous request cannot authorize closure.")
        if not why:
            why.append("The joint check left this request open.")
    reason = f'<p class="warning">{escape(" ".join(why))}</p>' if why else ""
    detail = f'<h4>{name} · Field check {badge(state)}</h4>{reason}{fields}'
    if shadow:
        return detail
    if len(edge["calls"]) == 1:
        return detail + '<h4>C · Conflict review</h4><p>Skipped because B did not close this request.</p>'
    review = edge["calls"][1]["response"]
    evidence = proof(edge.get("conflict"), lines, review["quote"], review["line"])
    return (detail + f'<h4>C · Conflict review {badge(edge["C"])}</h4>'
            f'<small>Model rationale · proposed {escape(review["status"])}</small>'
            f'<p>{escape(review["reason"])}</p>{evidence}')


def plan_detail(plan):
    fields = []
    for request in plan["plan"]["response"]["requests"]:
        for slot in request["slots"]:
            text = slot["phrase"].strip()
            value = (escape(text) if text and text in plan["question"]
                     else f'<span class="warning">{escape(text) or "Empty placeholder"} · invalid</span>')
            fields.append(f'<li><small>{escape(slot["field"])}</small>{value}</li>')
    verdict = "Accepted" if plan["requests"] else "Rejected · " + plan["plan"]["error"]
    facets = "".join(f'<li>{escape(x)}</li>' for x in plan["facets"])
    return ('<details class="plan"><summary>Question-only plans · B and C · ' + escape(verdict)
            + '</summary><div class="paired"><div><h4>A · Numbered facets</h4><ol>' + facets
            + '</ol></div><div><h4>B and C · Raw planner fields</h4><ul>' + "".join(fields)
            + '</ul></div></div><p>One empty or unanchored field invalidates the full plan in the frozen parser. '
              'The shadow parser ignores empty placeholders.</p></details>')


def trace(row, plan, lines, shadow):
    blind = row["blind"]["response"]
    if not row["bound"]:
        invalid = [k + " = " + str(v) for k, v in blind.items() if k != "bound" and not 0 <= v <= len(lines)]
        reason = ("Invalid reference in the blind check · " + ", ".join(invalid)
                  if invalid else "The question-blind check declined the proposed binding.")
        a = "All arms skipped the question-specific checks."
    else:
        reason = "The question-blind check accepted this candidate."
        if row["arms"]["A"]["state"] == "MISMATCH":
            a = "A flagged an explicit mismatch."
        else:
            linked = ", ".join(str(i) for i in row["links"]) or "none"
            a = f'A linked facets {linked} out of {len(plan["facets"])}.'
            if row["arms"]["A"]["state"] == "UNKNOWN":
                a += " At least one facet remained open."
    if not plan["requests"]:
        a += " The planner returned an invalid field, so B and C could not test this candidate."
    checks = "".join(edge_detail(e, lines) for e in row["edges"])
    if shadow["reused"]:
        extra = "<p>The diagnostic reused the original B decision.</p>"
    else:
        extra = "".join(edge_detail(e, lines, True) for e in shadow["edges"])
    return (f'<p>{escape(reason)} {escape(a)}</p>{checks}'
            f'<div class="shadow"><small>Exploratory · after scoring</small>{extra}</div>')


def sample(case, pair, plan, shadow):
    expected = case["expected"]
    lines = {f"line{i}": v for i, v in enumerate([case["result"], *case["context"]], 1)}
    quotes = "".join(f'<small>Line {i} · {"Result" if i == 1 else "Context"}</small><p>{escape(v)}</p>'
                     for i, v in enumerate(lines.values(), 1))
    states = {k: v["state"] for k, v in pair["arms"].items()}
    states["Shadow"] = shadow["state"]
    results = "".join(f'<div><small>{k}</small>{badge(v, expected)}</div>' for k, v in states.items())
    return (f'<article><div class="heading"><h3>{CATEGORIES[case["category"]]}</h3>'
            f'<small>{escape(case["id"])}</small></div><div class="source">{quotes}</div>'
            f'<p><small>Constructed target</small>{badge(expected)} {escape(case["rationale"])}</p>'
            f'<div class="states">{results}</div><details><summary>How the checks decided</summary>'
            f'{trace(pair, plan, lines, shadow)}</details></article>')


def load(root, scores):
    arms = score.score(root, scores, check=True)
    for file in ["outputs.sha256", "shadow_outputs.sha256"]:
        for entry in (scores / file).read_text().splitlines():
            digest, path = entry.split()
            if score.digest((root / Path(path).relative_to("data/ef4a")).read_bytes()) != digest:
                raise ValueError("Archived output changed")
    plans = {r["question"]: r for r in json.loads((root / "run/plans.json").read_bytes()) if "facets" in r}
    pairs = score.records((root / "run/pairs.jsonl").read_bytes())
    inputs = score.records((root / "inputs.jsonl").read_bytes())
    labels = score.records((root / "labels.jsonl").read_bytes())
    diag = json.loads((scores / "diagnostic.json").read_bytes())
    controls = json.loads((root / "shadow/controls.json").read_bytes())
    shadow = {r["id"]: r for r in controls}
    if (len(controls) != len(shadow) or shadow.keys() != pairs.keys()
            or set(plans) != {r["question"] for r in inputs.values()}):
        raise ValueError("Shadow or planner rows are not aligned")
    matrix = Counter(labels[k]["expected"] + "/" + r["state"] for k, r in shadow.items())
    if diag["matrix"] != matrix or sum(r["reused"] for r in controls) != diag["reused"]:
        raise ValueError("Shadow summary changed")
    groups = defaultdict(list)
    for key, row in inputs.items():
        groups[labels[key]["group"]].append(dict(row, **labels[key]))
    return arms, plans, pairs, groups, shadow, matrix


def build(root, scores):
    arms, plans, pairs, groups, shadow, matrix = load(root, scores)
    names = {"A": "All facets", "B": "Field checks", "C": "Conflict review"}
    metrics = ("recall", "false_closure", "wrong_binding", "mismatch_detection", "unknown")
    headers = ("Check", "True closures", "False closures", "Wrong bindings", "Near misses rejected", "Unknown", "Tokens")

    def table(rows):
        head = "".join(f"<th>{h}</th>" for h in headers)
        body = "".join("<tr>" + "".join(f'<td data-col="{h}">{v}</td>' for h, v in zip(headers, r, strict=True))
                       + "</tr>" for r in rows)
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    main = []
    for k, arm in arms.items():
        counts = [str(arm[m]["count"]) + "/" + str(arm[m]["total"]) for m in metrics]
        main.append([k + " · " + names[k], *counts, f'{arm["tokens"]:,}'])
    shadow_counts = [matrix["MATCH/MATCH"], matrix["MISMATCH/MATCH"] + matrix["UNKNOWN/MATCH"],
                     matrix["MISMATCH/MATCH"], matrix["MISMATCH/MISMATCH"],
                     sum(n for key, n in matrix.items() if key.endswith("/UNKNOWN"))]
    secondary = ["Parser repair", *[f"{x}/{n}" for x, n in zip(shadow_counts, (12, 24, 12, 12, 36))], "Replay"]
    options, panels = [], []
    for g, samples in sorted(groups.items()):
        question = samples[0]["question"]
        plan = plans[question]
        title = g + " · " + samples[0]["focus"].replace("_", " ").title()
        options.append(f'<option value="{g}">{escape(title)}</option>')
        cards = "".join(sample(r, pairs[r["id"]], plan, shadow[r["id"]])
                        for r in sorted(samples, key=lambda x: list(CATEGORIES).index(x["category"])))
        panels.append(f'<section id="{g}" hidden><h2>{escape(question)}</h2>{plan_detail(plan)}{cards}</section>')
    return (PAGE.replace("@MAIN@", table(main)).replace("@SHADOW@", table([secondary]))
            .replace("@OPTIONS@", "".join(options)).replace("@PANELS@", "".join(panels)))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>EF4A · Evidence checks</title>
<style>
*{box-sizing:border-box;min-width:0}
body{margin:0;background:#f1f6f4;color:#19383d;font:16px/1.5 system-ui,sans-serif;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main,header p{width:min(1060px,93%);margin:auto}
main{padding:0 0 3rem}
header{background:#11383e;color:white;padding:1rem 0;font-weight:600}
h1{font:500 clamp(2.3rem,5vw,3.7rem)/1.06 Georgia,serif;letter-spacing:-.032em;margin:1.4rem 0 .7rem}
h2{font-size:1.4rem;line-height:1.32;margin:1.4rem 0 .75rem}
h3,h4{margin:.6rem 0}
p{margin:.55rem 0 .85rem}
small,.note{display:block;color:#49666a;font-size:.875rem}
table{border-collapse:collapse;width:100%;background:white}
th,td{text-align:right;padding:.65rem .5rem;border-bottom:1px solid #d7e1de}
th{font-weight:600;font-size:.84rem;color:#4b666b;background:#e2eeeb}
th:first-child,td:first-child{text-align:left;font-weight:600}
.heading,nav,.states{display:flex;gap:.65rem;align-items:center;justify-content:space-between;flex-wrap:wrap}
nav{background:#14383e;color:white;border-radius:.85rem;padding:1rem;justify-content:center}
select,button{border:none;background:white;color:#15383c;border-radius:.42rem;padding:.5rem .75rem;font:inherit;cursor:pointer}
button:hover{background:#c8ebe1}
button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #c07823;outline-offset:3px}
.paired{display:grid;grid-template-columns:1fr 1fr;gap:1rem}
article,.plan,.shadow,.panel{background:white;border:1px solid #d2e1df;border-radius:1rem;margin:.8rem 0;padding:1.15rem}
.shadow{background:#fff9eb;border-color:#e4dbc3}
.shadow th{background:#f5eedc}
.shadow h2,.panel h2{margin-top:0}
.source{border-left:3px solid #31887d;background:#f4f8f7;padding:.75rem 1rem}
.source p:last-child{margin-bottom:0}
.states{justify-content:flex-start;gap:.75rem;padding:.5rem 0}
.states>div{flex:1}
.states>div:last-child{border-left:2px solid #dbc99d;padding-left:.75rem}
.badge{display:inline-block;font-weight:650;font-size:.79rem;padding:.16rem .55rem;border-radius:2rem}
.neutral{background:#e9eff1;color:#19383d}
.ok{background:#dbf4eb;color:#005c50}
.error,.warning{color:#943b21;background:#fff0e7}
.warning{padding:.32rem .55rem}
summary{color:#006d64;cursor:pointer;font-weight:650}
article>details{margin-top:.8rem;border-top:1px solid #d4e3df;padding-top:.8rem}
.checks{list-style:none;padding:0}
.checks li{display:grid;grid-template-columns:1.1fr .8fr 2fr;gap:.75rem;padding:.6rem 0;border-top:1px solid #d4e3df}
q{white-space:pre-wrap}
@media(max-width:820px){
 table,tbody,td,tr{display:block}
 thead{display:none}
 td,td:first-child{display:flex;text-align:right;justify-content:space-between;gap:.65rem;padding:.42rem}
 td:first-child{background:#e2eeeb}
 td:before{content:attr(data-col);color:#466264;text-align:left}
 .states>div{flex-basis:42%}
 .checks li,.paired{grid-template-columns:1fr;gap:.3rem}
 article,.plan,.shadow,.panel{padding:.8rem}
 nav label{text-align:center;width:100%}
 nav{padding:.6rem}
}
</style></head><body>
<header><p>MedHarness · Evidence first / EF4A · Private research</p></header>
<main>
<h1>When is the evidence sufficient?</h1>
<p>The system has one result and its context. Should it stop looking for evidence? Each of 12 fictional
questions has three versions of the evidence. One meets the request, one contradicts it and one leaves information out.
The checks see just one version at a time.</p>
<div class="panel">
<h2>No frozen check met the threshold</h2>
<p>A requires every planned facet to have a link. B tests each requested field and the joint result against exact source text.
C independently checks B's proposed matches for conflicts. Each approach starts with the same question-blind check.</p>
@MAIN@
<p><b>Required to proceed</b> · At least 10 of 12 true closures, zero false closures and at least 9 of 12 explicit near-miss rejections.
Advancement also requires a clean audit of prior cases and data separation.</p>
<p>Six plans included empty fields. The parser discarded each entire plan, affecting 18 examples.
Only 17 of 36 reached B’s field check. C blocked one incorrect closure but also lost two valid answers.</p>
<p class="note">False closures include near misses and missing evidence. Wrong bindings are the near misses marked complete.
An unknown decision leaves the request open. Tokens include one plan per question and actual verification calls.
A sensitivity check using any single linked facet closed all 12 positives and 11 of 24 negatives.</p>
</div>
<div class="shadow">
<h2>Exploratory replay · after scoring</h2>
<p>Ignoring empty fields recovered additional results. The repair reused 19 original B decisions and checked the remaining 17 cases.
It still accepted two incomplete candidates. This replay cannot reopen the frozen gate.</p>
@SHADOW@
<p class="note">On four previously examined questions, the frozen plans yielded zero eligible candidate comparisons.
The exploratory pass accepted one of 52 comparisons and three calls were truncated. The set of eligible comparisons changed.</p>
</div>
<h2>Inspect the paired evidence</h2>
<p>Select a question to see its three variants together. Open each decision to review field judgments, proposed quotes
and conflict checks. Green indicates agreement with the constructed target. Orange indicates a different decision.</p>
<p><button data-jump="G06">Comparator ambiguity ↗</button> <button data-jump="G10">Dose and time ↗</button>
<button data-jump="G08">Rejected quote ↗</button> <button data-jump="G02">Empty fields ↗</button></p>
<nav><label for="pick">Question</label><button data-delta="-1" aria-label="Previous question">←</button>
<select id="pick">@OPTIONS@</select><button data-delta="1" aria-label="Next question">→</button>
<button id="expand">Expand all</button></nav>
<div id="cases" aria-live="polite">@PANELS@</div>
<h2>How to read the decisions</h2>
<p>Match means the system considers the request complete. Mismatch indicates a reported conflict. Unknown means it could
not establish the link. The source offsets start at zero and exclude the final index. A matching quotation confirms
the text exists. Its interpretation can still be wrong.</p>
<p class="note">The synthetic author supplied the expected labels and explanations before inference. Those labels stayed
outside the model inputs. Qwen3.5-35B-A3B generated plans. GPT-OSS-20B evaluated candidate evidence. Displayed
model rationales are separate from the constructed labels. These examples are fictional and have no clinical use.
This small controlled diagnostic does not estimate retrieval quality, answer quality, competition scores or medical accuracy.</p>
</main>
<script>
const select=document.querySelector('#pick'),expand=document.querySelector('#expand');
const panels=Array.from(document.querySelectorAll('section'));
function current(){return panels[select.selectedIndex]}
function label(){
 const all=Array.from(current().querySelectorAll('details')).every(el=>el.open);
 expand.textContent=all?'Collapse all':'Expand all';
}
function show(i){
 select.selectedIndex=(i+panels.length)%panels.length;
 panels.forEach(p=>p.hidden=p!==current());label()
}
select.onchange=()=>show(select.selectedIndex);
expand.onclick=()=>{const open=expand.textContent==='Expand all';current().querySelectorAll('details').forEach(el=>el.open=open);label()};
for(const d of document.querySelectorAll('details')) d.ontoggle=label;
for(const b of document.querySelectorAll('[data-delta]')) b.onclick=()=>show(select.selectedIndex+Number(b.dataset.delta));
for(const b of document.querySelectorAll('[data-jump]')) b.onclick=()=>{select.value=b.dataset.jump;show(select.selectedIndex);document.querySelector('nav').scrollIntoView()};
select.value='G06';show(select.selectedIndex);
</script></body></html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/ef4a"))
    parser.add_argument("--scores", type=Path, default=Path("docs/results/ef4a"))
    parser.add_argument("--out", type=Path, default=Path("data/ef4a/report.html"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    payload = build(args.root, args.scores).encode()
    if not args.check:
        args.out.write_bytes(payload)
    if args.out.read_bytes() != payload:
        raise ValueError("Report is stale")
    print(args.out, score.digest(payload))


if __name__ == "__main__":
    main()
