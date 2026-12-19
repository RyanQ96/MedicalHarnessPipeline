"""Rebuild the standalone W15 experiment notebook with python -m scripts.w15_page."""
import json
from html import escape
from pathlib import Path

from medharness import reconsider as rc
from medharness.evaluate import digest
from scripts.w7_eval import SUPPORT
from scripts.w15_challenge import counts, read

ROOT = Path("docs/results/w15")
BASES = {"A": "Original baseline", "B2": "Fixed evidence, second run",
         "C1": "Fixed evidence with memory, first run"}
ACTIONS = {rc.CHECK: "Recheck", rc.WRITE: "Rewrite", rc.STOP: "Stop"}
SELECTORS = {"rule": "Rule", "model": "Model", "check": "Recheck only", "write": "Rewrite only"}


def load(file):
    return json.loads(file.read_text(encoding="utf-8"))


def esc(text):
    return escape(str(text))


def details(label, body, expanded=False):
    return f'<details{" open" if expanded else ""}><summary>{esc(label)}</summary>{body}</details>'


def table(headers, rows):
    heads = "".join(f'<th scope="col">{esc(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll" tabindex="0"><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>'


def trace(events, label="Decision log"):
    body = []
    for item in events:
        data = {k: v for k, v in item.items() if k not in ("stage", "seconds", "usage") and v is not None}
        usage = item.get("usage")
        desc = item["stage"]
        if usage:
            desc += f' · {usage["model"]} · {usage["prompt"]} input + {usage["completion"]} output'
        body.append(f'<b>{esc(desc)}</b><pre>{esc(json.dumps(data, ensure_ascii=False, indent=2))}</pre>')
    return details(label, "".join(body)) if body else ""


def baseline(q, arm):
    facts = "".join(f'<li><b>{n}/2 votes</b> · {esc(t)}</li>'
                    for n, t in zip(arm["votes"], q["targets"], strict=True))
    answer = []
    for row in arm["answer"]:
        refs = [f'<p>{esc(row["reason"])}</p>']
        for rid in row["refs"]:
            ref = arm["refs"][rid]
            refs.append(f'<p><b>{esc(rid)}</b> · {esc(ref["title"])}</p><blockquote>{esc(ref["excerpt"])}</blockquote>')
        answer.append(f'<li>{esc(row["text"])}' + details(
            f'W14 support · {row["support"]} · cited excerpts', "".join(refs)) + "</li>")
    return (details(f'Frozen answer · {len(answer)} sentences · {arm["supported"]} fully supported',
                    '<ol>' + "".join(answer) + '</ol>' if answer else '<p>Empty answer</p>') +
            details(f'Provisional targets · {arm["votes"].count(2)} of {len(q["targets"])} previously covered',
                    f'<ol>{facts}</ol><p>These evaluation targets were hidden during generation.</p>') +
            details(f'W14 comparison review · {arm["relation"]}',
                    "".join(f'<p>{esc(v["label"])} · {esc(v["why"])}</p>' for v in arm["readers"].values())))


def additions(outcome, limits, reviews, support):
    items = []
    for i, (a, keep, event) in enumerate(zip(outcome["additions"], limits["keep"], limits["events"], strict=True)):
        verdict = support[digest(a["audit"])]
        why = (event.get("response") or {}).get("reason") or event.get("error") or "No reason returned"
        state = "Kept" if keep else "Vetoed"
        excerpts = "".join(f'<li><b>{esc(ref)}</b> · {esc(txt)}</li>'
                           for ref, txt in zip(a["row"]["spans"], a["audit"]["excerpts"]["r1"], strict=True))
        labels = " / ".join(esc(review["quality"][i]) for review in reviews)
        items.append(f"""<div class="proposal {'kept' if keep else 'veto'}">
          <b>{state} after confirmation</b> · PMID {esc(a["pmid"])}
          <p class="quote">{esc(a["row"]["text"])}</p>
          <p><b>Constraint check</b> · {esc(why)}</p>
          <p><b>Qwen3 support</b> · {esc(verdict["support"])} · {esc(verdict["reason"])}</p>
          <p><b>Masked AI reviews</b> · {labels}</p>
          {details('Cited source lines', f'<ol>{excerpts}</ol>')}</div>""")
    if not items:
        return "<p>No sentence passed the first round of checks.</p>"
    for i, review in enumerate(reviews, 1):
        new = ", ".join(map(str, review["new"])) or "none"
        items.append(f'<p><b>Reader {i} · newly covered targets {esc(new)}</b><br>{esc(review["why"])}</p>')
        if review["subset"]:
            targets = ", ".join(map(str, review["subset"]["new"])) or "none"
            items.append(f'<p>Confirmed subset · targets {esc(targets)} · {esc(review["subset"]["why"])}</p>')
    return "".join(items)


def question(q, base, limits, reviews, support):
    name = f'{base}-{q["id"]}.json'
    row = load(ROOT / "replay" / name)
    if (row["id"], row["base"]) != (q["id"], base):
        raise ValueError(name)
    choice = row["choices"]
    gap = next(((ev.get("response") or {}).get("gap") for ev in row["events"]), None)
    actions = []
    n_linked = n_kept = 0
    for code, outcome in row["actions"].items():
        if code == rc.STOP:
            continue
        check = limits[name][code]
        linked, kept = len(outcome["additions"]), sum(check["keep"])
        n_linked += linked
        n_kept += kept
        votes = reviews.get((name, code), [])
        body = additions(outcome, check, votes, support)
        if votes:
            body += '<p class="muted">Both reviews cover the full set of linked additions, before confirmation.</p>'
        body += trace(outcome["events"] + check["events"], "Picks, checks, rejected candidates and token use")
        actions.append(details(f'{ACTIONS[code]} · {linked} linked → {kept} confirmed', body, bool(linked)))
    if not actions:
        actions = ["<p>Stop was the only available action.</p>"]
    title = f'{q["id"][-2:]} · {q["question"][:60]}… · {n_linked} → {n_kept}'
    return title, f"""<article hidden>
      <div class="eyebrow">{esc(q["id"])} · {base} · {esc(q["kind"].replace('_', ' '))}</div>
      <h3>{esc(q["question"])}</h3>
      <div class="choices"><b>Rule → {ACTIONS[choice["rule"]]}</b><b>Model → {ACTIONS[choice["model"]]}</b></div>
      <p>Model’s proposed gap · {esc(gap or "None recorded")}</p>{trace(row["events"], "Model choice and token use")}
      {baseline(q, q["arms"][base])}
      <h4>Available actions</h4>
      <p class="muted">Stop keeps the original answer. Each other action below is a separate alternative.</p>
      {''.join(actions)}</article>"""


def overview(base, history, metrics):
    totals = history["totals"][base]
    targets = sum(len(q["targets"]) for q in history["questions"])
    rows = {(r["stage"], r["selector"]): r for r in metrics if r["base"] == base}
    cards, matrix = [], []
    for stage, label in (("linked", "Linked"), ("confirmed", "Confirmed")):
        for selector, title in SELECTORS.items():
            r = rows[stage, selector]
            if selector in ("rule", "model"):
                cards.append(f"""<div class="metric"><b>{title} · {label}</b>
                  <strong>+{int(r['gain'])}</strong> provisional targets
                  <p>{int(r["added"])} added · {int(r["full"])} fully supported<br>
                  {int(r["outside"])} outside scope · {int(r["unsupported"])} unsupported</p></div>""")
            mix = " / ".join(str(r["actions"].get(a, 0)) for a in ACTIONS)
            matrix.append([label, title, mix, r["changed"], r["added"], r["full"], r["gain"], r["useful"],
                           r["outside"], r["unsupported"], f'{r["tokens"]:,}'])
    return f"""<section class="overview" hidden>
      <h2>{base} · {BASES[base]}</h2>
      <p>Stopping preserves {int(totals['hits'])}/{targets} provisional targets and
      {int(totals['supported'])}/{int(totals['sentences'])} fully supported sentences in W14, with zero extra tokens.</p>
      <div class="metrics">{''.join(cards)}</div>
      <h4>All policies · 18 questions each</h4>
      {table(["Stage", "Policy", "R / W / S", "Changed", "Added", "Full", "Gain", "Useful", "Outside", "Unsupported", "Extra tokens"], matrix)}
      <p class="muted">R / W / S counts recheck, rewrite and stop choices. Scroll across for all columns.</p></section>"""


def challenge(folder, name):
    path = ROOT / folder
    cases, labels, predictions = (read(path / f"{key}.jsonl") for key in ("items", "key", "predictions"))
    scores = load(path / "score.json")
    if counts(predictions, labels) != scores:
        raise ValueError("Challenge results do not match the published counts")
    policies = {"prior_accept": "Two-vote exclusion", "accept": "Indexed match"}
    if folder == "confirm":
        policies["confirmed_accept"] = "With confirmation"
    size = len(cases) // 3
    rows = []
    failures = set()
    for key, label in policies.items():
        score = scores[key]
        mistakes = [i for i, r in predictions.items() if r[key] and not labels[i]["scope"]]
        rows.append([label, f'{score.get("TP", 0)} / {size}', f'{score.get("FN", 0)} / {size}',
                     f'{len(mistakes)} / {size}', f'{score.get("FP", 0) - len(mistakes)} / {size}'])
        failures.update(i for i, r in predictions.items() if r[key] != (labels[i]["scope"] and labels[i]["support"]))
    listing = []
    for i in sorted(cases, key=lambda k: k not in failures):
        case, ref, pred = cases[i], labels[i], predictions[i]
        kind = ("Changed assertion" if not ref["support"] else
                "In scope" if ref["scope"] else "Outside scope")
        outcome = " · ".join(f'{label} {"accepted" if pred[key] else "rejected"}' for key, label in policies.items())
        body = f"""<h4>{esc(case['question'])}</h4>
          <p class="quote">{esc(case['claim'])}</p><b>{outcome}</b>
          <p>Author key · {esc(ref['reason'])}</p>
          <p>Shared evidence check · {"passed" if pred["support"] else "failed"}</p>
          {details("Excerpts", "<ol>" + "".join(f"<li>{esc(x)}</li>" for x in case["excerpts"]) + "</ol>")}
          {trace(pred["events"], "Model decisions and reasons")}"""
        listing.append(details(f'{"Mismatch" if i in failures else "Agreement"} · {kind} · PMID {case["pmid"]} · {case["title"]}', body))
    return f"""<section><div class="eyebrow">{size} papers · {len(cases)} cases</div><h3>{name}</h3>
      {table(["Policy", "Correct accepts", "False rejects", "Outside accepted", "Changed accepted"], rows)}
      {details(f'Explore {len(cases)} cases · {len(failures)} with at least one mismatch', ''.join(listing))}</section>"""


def prompts():
    return "".join(details(name, f"<pre>{esc(text)}</pre>") for name, text in [
        ("Choose one action", rc._CHOOSE), ("Pick records", rc._PICK), ("Write a new sentence", rc._WRITE),
        ("Check source support", rc.study_binding._VERIFY), ("Match request and evidence line", rc._SCOPE),
        ("Check novelty", rc._NOVEL), ("Confirm constraints", rc._CHECK_LIMITS),
        ("Earlier scope exclusion", rc.synth._PRUNE), ("Earlier scope appeal", rc.synth._REVIEW),
        ("Independent support screen", SUPPORT)])


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f3f5f4;color:#172f39;font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
header{background:#103540;color:#f6f8f7;padding:36px 0}
main,.container{width:min(1140px,93%);margin:auto}
nav,.choices,.controls{display:flex;flex-wrap:wrap;gap:10px 20px;align-items:center}
a{color:inherit;text-underline-offset:4px}
header p{max-width:850px;color:#daebe8}
h1{font:normal clamp(34px,4.2vw,57px)/1.1 Georgia,serif;margin:18px 0}
h2{font-size:25px;margin:20px 0 8px}
h3{font-size:20px;line-height:1.4;margin:12px 0}
h4{margin:18px 0 8px}
p{margin:10px 0}
.eyebrow{font:700 12px/1.5 monospace;letter-spacing:1.4px;text-transform:uppercase;color:#14695f}
header .eyebrow{color:#78dabb}
nav{margin-top:22px;font-size:15px}
section,article,.metric{background:white;border:1px solid #d6e0dd;padding:clamp(14px,2vw,27px);border-radius:13px;margin:15px 0}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.metric{margin:4px 0;background:#f6f8fb;padding:14px;font-size:14px}
.metric:nth-child(n+3){background:#e4f4ed}
.metric strong{display:block;font:normal 42px Georgia,serif;color:#075c51}
.metric p,.muted{font-size:14px;color:#49616a}
.scroll{overflow:auto}
table{font-size:14px;width:100%;border-collapse:collapse;text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
td,th{padding:9px 8px;border-bottom:1px solid #e5ebea}
th{background:#f0f5f4;font-weight:600}
td:first-child,th:first-child{text-align:left}
tr:hover{background:#edf7f6}
.controls{margin:18px 0}
select,button{font:inherit;background:white;border:1px solid #8aaba6;border-radius:8px;padding:8px 11px;max-width:100%;color:#0a514b}
button,summary,select{cursor:pointer}
button:hover,summary:hover{color:#065445;background:#eef7f4}
summary{padding:11px 0;color:#0c5a52;font-weight:600}
details{margin:8px 0;border-top:1px solid #dbe5e3}
details[open]>summary{color:#143942}
li{margin:9px 0}
pre{white-space:pre-wrap;background:#f1f4f5;padding:12px;font-size:14px}
blockquote,.proposal{margin:14px 0;padding:13px;background:#f6f8f8;border-left:4px solid #a5b7bc}
.kept{background:#eff9f4;border-color:#218468}
.veto{background:#fdf4ea;border-color:#bc6638}
.quote{font:20px/1.5 Georgia,serif}
.choices{color:#096457}
footer{padding:25px 0}
@media(max-width:880px){.metrics{grid-template-columns:1fr 1fr}.metric{padding:10px}ol{padding-left:20px}}
@media(max-width:450px){.metric{font-size:13px}.metric p{font-size:13px}.controls{gap:8px}header{padding:20px 0}}
"""

JS = """
const base=document.querySelector('#base'), pick=document.querySelector('#pick');
const groups=[...document.querySelectorAll('.group')];
function show(){
  groups.forEach((g,i)=>{
    g.hidden=i!==base.selectedIndex;
    g.querySelectorAll('article').forEach((a,j)=>a.hidden=j!==pick.selectedIndex);
  });
  document.querySelectorAll('.overview').forEach((s,i)=>s.hidden=i!==base.selectedIndex);
  document.querySelector('#arm').textContent=base.value;
}
function refresh(index){
  pick.replaceChildren(groups[base.selectedIndex].querySelector('template').content.cloneNode(true));
  pick.selectedIndex=index;
  show();
}
base.onchange=()=>refresh(pick.selectedIndex);
pick.onchange=show;
document.querySelectorAll('[data-step]').forEach(b=>b.onclick=()=>{
  const n=pick.length;
  pick.selectedIndex=(pick.selectedIndex+Number(b.dataset.step)+n)%n;
  show();
});
document.querySelectorAll('[data-q]').forEach(b=>b.onclick=()=>{
  base.selectedIndex=Number(b.dataset.base||0);
  refresh(Number(b.dataset.q)-1);
  document.querySelector('#questions').scrollIntoView();
});
refresh(17);
"""


def build():
    history = load(Path("docs/results/w14/w14.json"))
    metrics = load(ROOT / "summary.json")
    limits, support, key, x, y, sx, sy = [load(ROOT / f"{k}.json") for k in
                                          ("limits", "support", "case-map", "x", "y", "subx", "suby")]
    reviews = {}
    for case, item in key.items():
        sub = "s" + case[1:]
        reviews[item["path"], item["action"]] = [dict(r[case], subset=s.get(sub)) for r, s in ((x, sx), (y, sy))]
    groups = []
    for base in BASES:
        options, articles = [], []
        for q in history["questions"]:
            title, body = question(q, base, limits, reviews, support)
            options.append(f'<option>{esc(title)}</option>')
            articles.append(body)
        groups.append(f'<div class="group"><template>{"".join(options)}</template>{"".join(articles)}</div>')
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MedHarness · W15 experiment notebook</title><style>{CSS}</style></head><body>
<header><div class="container"><div class="eyebrow">MedHarness &nbsp; / &nbsp; W15 &nbsp; / &nbsp; Offline research notebook</div>
<h1>Can one more check recover missing facts?</h1>
<p>On baseline A, rechecking alone, the fixed rule and the model kept the same four sentences after confirmation.
They used 27,388, 48,913 and 67,317 extra tokens respectively. Both masked AI readers found three additions useful and flagged an unsupported qualifier in Q18.</p>
<p>Rechecking alone merits further testing. These exploratory results provide no official score or clinical validation.</p>
<nav><a href="#results">Replay results</a><a href="#questions">Questions</a><a href="#challenge">Component tests</a><a href="#prompts">Prompts</a><a href="#calibration">Expert pilot</a></nav></div></header>
<main><noscript>Enable JavaScript to switch between replay results and questions.</noscript>
<h2 id="results">Replay results</h2>
<p>Each starting answer comes from W14. A is the primary comparison, B2 tests repetition and C1 includes an earlier comparison error.
All three use the same 18 retired questions. The 54 states are correlated.</p>
<div class="controls"><label for="base">Starting answers</label><select id="base">
{''.join(f'<option value="{k}">{k} · {v}</option>' for k,v in BASES.items())}</select></div>
<p><b>Linked</b> additions passed checks for source support, requested scope and novelty.
<b>Confirmed</b> additions also survived a separate check of question constraints.</p>
{''.join(overview(b, history, metrics) for b in BASES)}
<details><summary>How to read the replay</summary>
<p>The rule rechecks previously vetoed findings first, rewrites unused eligible records if rechecking is unavailable and otherwise stops. The model chooses from the same menu. Single-action policies stop when their action is unavailable.</p>
<p>Each available action ran once per state. Every policy choosing that action shares the same result.
At most two additions can bring an answer to ten sentences. Earlier text stays frozen, including errors.
There is no new search or new comparison generation. Truncated outputs cannot authorize a change.</p>
<p><b>Changed</b> counts questions with additions. <b>Added</b> counts new sentences.
<b>Full</b> counts additions rated fully supported by a separate Qwen3 screen.
<b>Gain</b> counts provisional targets both masked AI readers found newly covered. Partial sets were reviewed again.
W14 target hits required two votes.</p>
<p><b>Useful</b>, <b>Outside</b> and <b>Unsupported</b> count agreed sentence labels from those readers.
An unsupported qualifier can coexist with a recovered target. Extra tokens include input and output for the chosen action, model selection when used and any confirmation calls.</p></details>
<h2 id="questions">Question explorer · <span id="arm"></span></h2>
<p>Counts in the menu show linked → confirmed additions across all alternatives. Change starting answers above to inspect the same question in another run.</p>
<div class="controls"><button data-q="6" data-base="2">C1 · 06 · CLEAR</button><button data-q="4">A04 · Wrong endpoint</button><button data-q="15">A15 · Partial veto</button>
<button data-q="18">A18 · Support disagreement</button></div>
<div class="controls"><button data-step="-1">Previous</button><select id="pick" aria-label="Question"></select><button data-step="1">Next</button></div>
{''.join(groups)}
<h2 id="challenge">Component tests</h2>
<p>Each paper contributes three authored cases. One is supported and in scope, one is supported but outside scope and one changes an assertion.
The policies share a source check. The earlier method excludes a finding when both scope checks object.
The indexed method requires a request and a result line. Agreement compares final admission to the author key.</p>
<p>Errors on the transfer cases motivated the added confirmation step. Only the separate confirmation set tested that step.
Zero false accepts there still leaves two missed valid cases. Neither small set measures whole-answer performance.</p>
{challenge('transfer', 'Transfer · before the final revision')}
{challenge('confirm', 'Confirmation · eight additional papers')}
<h2 id="prompts">Prompt library</h2>
<p>System instructions for the replay, earlier exclusion tests and independent support screen. Expand a question’s decision log for actual model outputs.</p>
{prompts()}
<h2 id="calibration">Medical expert pilot</h2>
<section><h3>Coordinator notes · keep this notebook separate from the review form</h3>
<p>Send only the standalone review form. Each expert works privately. Ask a subject specialist to skip unfamiliar work. Start with one independent rating per case and a second rating on four overlap cases, 01, 06, 07 and 11. Follow up only on unresolved decisions that would change a rule or a ranking. No expert labels have been collected yet.</p>
{table(["Items", "Decision", "Use of a correction"], [
    ("01–03", "Citation support", "Identify the first unsupported clause and its smallest repair."),
    ("04–06", "Scope", "Separate incomplete answers from wrong populations, reports or outcomes."),
    ("07–08", "Target coverage", "Distinguish a flawed target from different but equivalent wording."),
    ("09–11", "Evidence relationship", "Separate mixed evidence from contradiction and incompatible settings."),
    ("12", "Answer preference", "Check whether a useful addition changes the preferred answer.")])}
<p>In item 01 the W14 citation omits the title. The same claim appears in W15 with the title included. The two inputs are related but distinct. In 06 the extra check removed the CLEAR hazard ratio because that sentence omitted the other trials. Item 07 split the earlier coverage readers. Item 11 tests competing scientific interpretations.</p>
<p>Collect the latest JSONL export from each reviewer. Separate pending, flagged, skipped and unsure ratings. Adjudicate disputes privately, retaining the evidence and an example where each proposed rule must not apply. Keep all returns outside source control.</p>
<p>Use these examples for debugging. Freeze any revised rules before an independent test split by study and question. Measure false removals, false acceptance, unsupported qualifiers and pairwise preference agreement separately. A single pair with fixed ordering cannot establish ranking accuracy. Do not train a reward model on these ratings.</p></section>
<footer class="muted">MedHarness · W15 · AI-generated research outputs may contain errors. For experimental analysis only.</footer>
</main><script>{JS}</script></body></html>"""


if __name__ == "__main__":
    output = Path("data/w15/MedHarness-W15.html")
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(build(), encoding="utf-8")
