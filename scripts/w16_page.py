"""Build the offline W16 notebook with python -m scripts.w16_page."""
import json
from html import escape
from pathlib import Path

from medharness import condition_graph as graph
from scripts.w7_eval import SUPPORT
from scripts.w8_metrics import fact_id
from scripts.w16_measure import QIDS, compare, paired, summarize

ROOT = Path("docs/results/w16")
ARMS = {"A": "Frozen answer", "R": "Raw lines", "B": "Study table",
        "C": "Graph edges", "D": "Graph + coverage plan"}
PAIRS = {"D-A": "Overall change", "D-C": "Coverage planning", "C-B": "Graph vs. table",
         "B-R": "Structured fields", "R-A": "Raw lines", "B-A": "Study table", "C-A": "Graph edges"}


def check(summary, notebook):
    """Prevent mixing a measurement file with stale answers, votes or support labels."""
    qs = notebook["questions"]
    rows = {r["qid"]: r for r in summary["rows"]}
    if (len(qs) != len(summary["rows"]) or len(qs) != len(QIDS)
            or set(rows) != {q["id"] for q in qs} or set(rows) != QIDS):
        raise ValueError("Expected matching W16 question IDs")
    if len(notebook["dev"]) != 2 or {q["id"] for q in notebook["dev"]} != {"Q7", "Q9"}:
        raise ValueError("Expected both retired development cases")
    for q in qs:
        qid = q["id"]
        frozen = q["arms"]["A"]["answer"]
        for name in ARMS:
            arm = q["arms"][name]
            answers = arm["answer"]
            edits = [s for a, s in zip(frozen, answers, strict=True) if a["text"] != s["text"]]
            hits = [fact_id(qid, f"n{i}") for i, v in enumerate(arm["votes"], 1) if v == 2]
            counts = dict(facts=len(q["targets"]), credited=hits, both=len(hits),
                          split=arm["votes"].count(1), sentences=len(answers), edits=len(edits),
                          supported=sum(s["support"] == "full" for s in answers),
                          overreach=sum(s["overreach"] for s in answers),
                          edited_supported=sum(s["support"] == "full" for s in edits))
            if (len(arm["votes"]) != 4 or set(arm["votes"]) - {0, 1, 2}
                    or any(rows[qid][name][k] != v for k, v in counts.items())):
                raise ValueError(f"Review mismatch for {qid}/{name}")
    totals = summarize(summary["rows"], ARMS)
    if totals != summary["totals"] or any(
            summary["pairs"][p] != compare(summary["rows"], p, totals) for p in PAIRS):
        raise ValueError("Totals or comparisons disagree with individual measurements")
    return rows


def details(label, body):
    return f"<details><summary>{escape(label)}</summary>{body}</details>"


def table(headers, rows):
    """Rows contain markup. Escape free text before passing it here."""
    heads = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
    body = "".join('<tr>' + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="scroll" tabindex="0"><table><thead><tr>{heads}</tr></thead><tbody>{body}</tbody></table></div>'


def signed(n):
    return f"{n:+,}" if n else "0"


def ratio(r):
    return f"{r:.3f}×" if r is not None else "—"


def overview(summary):
    totals, pairs = summary["totals"], summary["pairs"]
    a, d, change = totals["A"], totals["D"], pairs["D-A"]
    cards = [
        ("Credited targets", f'{a["both"]} → {d["both"]}', f'{change["gains"]} gained · {change["lost"]} lost'),
        ("Full support", f'{a["supported"]} → {d["supported"]}', f'of {a["sentences"]} sentences per arm'),
        ("Edited sentences in D", d["edits"], f'{d["edited_supported"]} rated fully supported'),
        ("Logical tokens", ratio(change["cost_ratio"]), f'{signed(d["tokens"] - a["tokens"])} vs. A'),
    ]
    metrics = "".join(f"<div>{k}<strong>{v}</strong>{note}</div>" for k, v, note in cards)
    arms, pairs_table = [], []
    for name, label in ARMS.items():
        t = totals[name]
        edits = f'{t["edited_supported"]}/{t["edits"]}' if t["edits"] else "—"
        arms.append([f"<b>{name}</b> · {label}", f'{t["both"]}/{t["facts"]}', t["split"],
                     f'{t["supported"]}/{t["sentences"]}', t["overreach"], t["changed_questions"],
                     edits, f'{t["calls"]:,}', f'{t["tokens"]:,}', signed(t["tokens"] - a["tokens"])])
    for pair, label in PAIRS.items():
        new, base = pair.split("-")
        p = pairs[pair]
        lo, hi = p["leave_one_out"]
        pairs_table.append([f'<button data-pick="{pair}">{base} → {new} · {label}</button>',
                            p["gains"], p["lost"], signed(p["delta"]),
                            f'{p["wins"]} / {p["ties"]} / {p["losses"]}',
                            f'{p["sign_p"]:.4f}', f"{signed(lo)} to {signed(hi)}",
                            signed(totals[new]["supported"] - totals[base]["supported"]),
                            ratio(p["cost_ratio"])])
    return f"""
    <section id="results">
    <div class="kicker">01 &nbsp; Results · 12 new questions</div>
    <h2>Frozen answer (A) → graph with a coverage plan (D)</h2>
    <div class="metrics">{metrics}</div>
    <p>Two masked AI readers had to agree that an answer covered a target. One vote counts as a split.
    A separate Qwen3 review checked each sentence against its own cited excerpts.
    A credited target can appear in a sentence that fails the support check.</p>
    <aside>
    <h3>One question accounts for the entire gain in C</h3>
    <p>Graph edges alone (C) reached {totals["C"]["both"]}/{a["facts"]} targets. All four gains came from
    W16_EXT_06. Omitting that question leaves C tied with A. The cure rates were already present.
    C added study descriptions in three sentences, and the readers credited all four targets across the answer.
    The fourth sentence stayed unchanged.</p>
    <p>Adding coverage planning (D) left the total at {d["both"]}/{d["facts"]}, level with A.
    D proposed two edits on W16_EXT_06. The second wrongly assigned a result from the first trial to the
    second trial. A blanket rule blocking years in new phrases stopped both edits before verification.
    The system did not diagnose the attribution error.
    D edited only W16_EXT_07, which already had full target credit. Its second sentence repeats the confidence
    interval and P value despite receiving a full support rating.</p>
    <div class="controls">
      <button data-case="W16_EXT_06" data-view="C-A">06 · All four gains</button>
      <button data-case="W16_EXT_06" data-view="D-C">06 · Rejected dates</button>
      <button data-case="W16_EXT_07" data-view="D-A">07 · Repeated interval</button>
      <button data-case="W16_EXT_10" data-view="D-A">10 · Existing overreach flag</button>
    </div>
    </aside>
    <h3>Five versions of the same starting answers</h3>
    {table(["Arm", "Targets", "Splits", "Full support", "Overreach", "Questions edited",
            "Full / edited", "Calls", "Tokens", "Δ tokens vs. A"], arms)}
    <p class="note">Edits count sentence text changes relative to A. Overreach counts flagged sentences.
    Logical tokens include input and output for the full answer pipeline in each arm, including shared work and any
    planning or verification calls. Evaluation costs are excluded.</p>
    <h3>Paired comparisons</h3>
    <p>Select a comparison to see where the scores changed. Arrows run from control to candidate.</p>
    {table(["Control → candidate", "Gained", "Lost", "Net", "Win / tie / loss", "Sign p",
            "Omit one · net", "Δ full", "Token ratio"], pairs_table)}
    <p class="note">Gains and losses count targets. Wins, ties and losses count questions by net change.
    The two-sided exact sign test drops ties, including equal swaps. P values are unadjusted.
    “Omit one” gives the range of net target changes after dropping each question in turn.
    Δ full counts the change in sentences rated fully supported.</p>
    </section>"""


def excerpts(ids, refs):
    return "".join(f'<p><b>{escape(sid)}</b> · {escape(refs[sid]["title"])}</p>'
                   f'<blockquote>{escape(refs[sid]["excerpt"])}</blockquote>' for sid in ids)


def highlight(before, after):
    """Mark one inserted phrase, allowing the original initial to change case after a prefix."""
    extra = len(after) - len(before)
    if extra <= 0:
        return escape(after)
    start = 0
    if after[extra:].lower() != before.lower():
        # Prefer the original suffix when both the edit and the following text
        # begin with a parenthesis, as in a repeated confidence interval.
        start = len(before)
        while start and before[start - 1] == after[start + extra - 1]:
            start -= 1
        if before[:start] != after[:start]:
            return escape(after)
    return (escape(after[:start]) + "<mark>" + escape(after[start:start + extra])
            + "</mark>" + escape(after[start + extra:]))


def sentence(s, original, refs):
    review, reason = "", ""
    if "support" in s:
        label = s["support"]
        if s["overreach"]:
            label += " · overreach"
        level = "ok" if label == "full" else "warn"
        review = f'<span class="{level}">Support · {escape(label)}</span>'
        reason = f'<p><b>Qwen3</b> · {escape(s["reason"])}</p>'
    body = reason + excerpts(s["spans"], refs)
    count = len(s["spans"])
    refs_label = f'{count} cited excerpt{"s" if count != 1 else ""}' + (" and review" if reason else "")
    return f'<p class="claim">{highlight(original, s["text"])}</p>{review}' + details(refs_label, body)


def trace(events, refs):
    if not events:
        return "<p>No enrichment step recorded.</p>"
    spans, decisions, proposals, gaps, usage, log = {}, [], [], [], 0, []
    for event in events:
        stage = event["stage"]
        bill = event.get("usage")
        if bill:
            usage += bill["prompt"] + bill["completion"]
        response = event.get("response") or {}
        if stage == "binding_graph":
            spans = event["spans"]
        elif stage == "binding_coverage":
            gaps = response.get("gaps", [])
        elif stage == "binding_write":
            proposals = response.get("edits", [])
        elif stage == "binding_decision":
            decisions.append(event)
        payload = {k: v for k, v in event.items() if k not in ("seconds", "stage") and v is not None}
        log.append(f'<b>{escape(stage)}</b><pre>{escape(json.dumps(payload, ensure_ascii=False, indent=2))}</pre>')

    body = []
    if gaps:
        body.append("<b>Proposed gaps</b><ul>" + "".join(
            f'<li>{escape(g["finding"])} · {escape(g["missing"])}</li>' for g in gaps) + "</ul>")
    pending = {d["finding"]: d for d in decisions}
    seen = set()
    for edit in proposals:
        fid = edit["finding"]
        decision = pending.pop(fid, None)
        state = "Skipped · duplicate finding" if fid in seen else "No decision recorded"
        level = "note"
        seen.add(fid)
        if decision:
            state, level = ("Accepted", "ok") if decision["accepted"] else ("Rejected", "warn")
            if decision["flags"]:
                state += " · " + ", ".join(decision["flags"])
        lines = edit["evidence"]
        cited = [spans[i] for i in lines if i in spans and spans[i] in refs]
        evidence = details("Proposed sources · " + ", ".join(lines), excerpts(cited, refs)) if cited else ""
        body.append(f'<div class="proposal"><b>{escape(fid)}</b> · <span class="{level}">{escape(state)}</span>'
                    f'<p>{escape(edit["phrase"])}</p>{evidence}</div>')
    if not proposals:
        body.append("<p>No proposed insertion.</p>")
    for event in events:
        if event.get("error"):
            body.append(f'<p class="warn">{escape(str(event["error"]))}</p>')
    accepted = sum(d["accepted"] for d in decisions)
    counts = f'{accepted} accepted · {len(decisions) - accepted} rejected · {usage:,} tokens'
    return f'<p><b>{counts}</b></p>' + "".join(body) + details("Graph, model outputs and token use", "".join(log))

def comparison(summary, pair):
    new, base = pair.split("-")
    rows = []
    for row in summary["rows"]:
        m = paired(row, pair)
        full = m["supported"] - m["base_supported"]
        flags = []
        if m["lost"]:
            flags.append("Lost target")
        if full < 0:
            flags.append("Support fell")
        if row[new]["edited_supported"] < row[new]["edits"]:
            flags.append("Check edit")
        if row[new]["overreach"]:
            flags.append("Overreach")
        rows.append([f'<button data-question="{escape(m["qid"])}">{escape(m["qid"])}</button>',
                     f'{m["base_both"]} → {m["both"]}', m["gains"], m["lost"], signed(m["delta"]),
                     f'{m["base_supported"]} → {m["supported"]}', signed(m["tokens"] - m["base_tokens"]),
                     f'<span class="warn">{" · ".join(flags)}</span>'])
    return (f'<div data-pair="{pair}" hidden>' +
            table(["Question", f"Targets · {base} → {new}", "Gained", "Lost", "Net", "Full support",
                   "Δ tokens", "Review flags"], rows) + "</div>")


def question(q, stats):
    arms, targets, answers, logs = q["arms"], [], [], []
    for i, target in enumerate(q["targets"]):
        votes = []
        for name in ARMS:
            count = arms[name]["votes"][i]
            votes.append(f'<span class="v{count}" data-vote="{name}">{name} · {count}/2</span>')
        targets.append(f'<li><div class="votes">{"".join(votes)}</div>{escape(target)}</li>')
    for i, original in enumerate(arms["A"]["answer"]):
        cols = []
        for name in ARMS:
            s = arms[name]["answer"][i]
            changed = s["text"] != original["text"]
            title = name + (" · Edited" if changed else " · Original")
            cols.append(f'<div data-arm="{name}"><b>{title}</b>'
                        + sentence(s, original["text"], arms[name]["refs"]) + "</div>")
        answers.append(f'<h4>Sentence {i + 1}</h4><div class="columns">{"".join(cols)}</div>')
    for name, label in ARMS.items():
        t = stats[name]
        log = trace(arms[name]["events"], arms[name]["refs"]) if name != "A" else "<p>Shared starting answer.</p>"
        logs.append(f'<div data-arm="{name}"><h4>{name} · {label}</h4>'
                    f'<p>{t["calls"]} calls · {t["tokens"]:,} total tokens</p>{log}</div>')
    return f"""<article data-id="{escape(q["id"])}" hidden>
      <div class="kicker">{escape(q["id"])}</div>
      <h3>{escape(q["question"])}</h3>
      <h4>Provisional targets · votes from both readers</h4>
      <ol>{"".join(targets)}</ol>
      <h3>Edits and decisions</h3>
      <p class="note">The decision counts and token subtotal cover enrichment only. F numbers refer to original sentence positions.
      A rejected proposal stays out of the final answer.</p>
      <div class="columns">{"".join(logs)}</div>
      <h3>Answer and citations</h3>
      <p class="note">Highlighted phrases show additions relative to the frozen answer A in either column.
      Expand a sentence’s evidence for the support rationale and source text.</p>
      {"".join(answers) or "<p>The starting answer was empty.</p>"}
      </article>"""


def dev_case(q):
    rows = []
    for i, (before, after) in enumerate(zip(q["old"], q["new"], strict=True), 1):
        cols = []
        for s, label in ((before, "W14 · B2"), (after, "D · Replay")):
            cols.append(f'<div><b>{label}</b>' + sentence(s, before["text"], q["refs"]) + "</div>")
        rows.append(f'<h4>Sentence {i}</h4><div class="columns">{"".join(cols)}</div>')
    return details(f'W14 · B2 · {q["id"]} · {q["question"]}', trace(q["events"], q["refs"]) + "".join(rows))


def prompts():
    return "".join(details(name, f"<pre>{escape(text)}</pre>") for name, text in [
        ("D · Identify missing study conditions", graph._PLAN),
        ("R, B, C and D · Propose an insertion", graph._ENRICH),
        ("R, B, C and D · Verify the revised finding", graph._VERIFY),
        ("All five arms · Independent sentence support", SUPPORT)])


CSS = """
*{box-sizing:border-box}
[hidden]{display:none!important}
body{margin:0;color:#182e38;background:#f2f5f4;font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
header{background:#103540;color:#f6faf9;padding:36px 0}
main,.container{width:min(1170px,94%);margin:auto}
.kicker{font:700 12px/1.45 monospace;text-transform:uppercase;letter-spacing:1.4px;color:#0c695b}
header .kicker{color:#8de2ca}
header p{color:#dcece9;max-width:840px}
h1{font:normal clamp(33px,4.3vw,58px)/1.08 Georgia,serif;margin:16px 0}
h2,h3,h4{margin:18px 0 8px;line-height:1.28}
h2{font-size:clamp(23px,2.5vw,29px)}
h3{font-size:21px;margin-top:26px}
p{margin:10px 0}
nav,.controls,.votes{display:flex;flex-wrap:wrap;align-items:center;gap:8px 16px}
nav{margin-top:23px}
a{color:inherit;text-underline-offset:4px}
section,article{background:white;border:1px solid #d6e0df;padding:clamp(13px,2vw,26px);margin:16px 0;border-radius:14px}
.metrics,.columns{display:grid;gap:12px;grid-template-columns:repeat(4,minmax(0,1fr))}
.metrics{margin:18px 0}
.metrics>div,.columns>div{border-radius:10px;background:#f2f6f7;padding:14px;min-width:0}
.metrics>div{font-size:14px;color:#38555c}
.metrics>div:first-child,.candidate{background:#e1f4ec!important}
.metrics strong{display:block;font:normal clamp(29px,3.3vw,42px)/1.35 Georgia,serif;color:#075c51}
aside{margin:20px 0;padding:16px 20px;border-left:4px solid #167a69;background:#f1f7f5}
aside h3{margin-top:0}
aside .controls{margin-bottom:0;font-size:14px}
.note,footer{color:#425d65;font-size:14px}
.scroll{overflow-x:auto}
table{font-size:14px;text-align:right;white-space:nowrap;border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:8px;border-bottom:1px solid #e3ebe9}
th{background:#edf4f2;font-weight:600}
td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:white}
th:first-child{background:#edf4f2}
tr:hover,tr:hover td{background:#f4f9f8}
.controls{margin:16px 0}
select,button{font:inherit;max-width:100%;padding:8px 10px;border:1px solid #91b5ac;background:white;color:#075c51;border-radius:7px}
button,select,summary{cursor:pointer}
td button{font-weight:600;padding:4px 8px}
button:hover,summary:hover{color:#064d41;background:#e3f3ee}
.columns{grid-template-columns:repeat(2,minmax(0,1fr))}
.columns h4{margin:2px 0 8px}
.columns>div{border:1px solid #dce7e4}
.votes{margin:8px 0 4px;gap:6px}
.votes span,.warn,.ok{font-size:14px;padding:2px 7px;border-radius:4px}
.votes span{border:1px solid transparent}
.votes .chosen{border-color:#093f45;font-weight:700}
.v0{background:#eef1f2;color:#405357}
.v2,.ok{background:#d4eee3;color:#065645}
.v1,.warn,mark{background:#fbe8cb;color:#863907}
.warn:empty{display:none}
li{margin:12px 0}
.claim{font:20px/1.5 Georgia,serif}
summary{color:#0b5b50;font-weight:600;padding:11px 0}
details{border-top:1px solid #d4dfdd;margin-top:10px}
blockquote,.proposal,pre{margin:12px 0;padding:12px;background:white;border-left:3px solid #6da09a;font-size:15px}
blockquote,pre{white-space:pre-wrap}
pre{font-size:14px;background:#f4f6f7}
footer{padding:12px 0 30px}
@media(max-width:900px){.metrics{grid-template-columns:1fr 1fr}.controls{gap:7px}ol,ul{padding-left:22px}}
@media(max-width:680px){.columns{grid-template-columns:1fr}.metrics{gap:8px}
.metrics>div{font-size:13px;padding:10px}.claim{font-size:18px}header{padding:22px 0}
.controls select{flex:1 1 100%;width:0}#pick{order:-1}.columns>div{padding:10px}
td,th{padding:6px}td button{font-size:13px}
td:first-child,th:first-child{min-width:126px;max-width:130px;white-space:normal;overflow-wrap:normal}
td button[data-question]{white-space:nowrap}
td button[data-pick]{text-align:left;width:110px}
.votes{gap:3px}.votes span{font-size:12px;padding:2px 4px}
aside{padding:12px}#answers .controls{font-size:14px}}
"""

JS = """
const pair = document.querySelector('#pair');
const pick = document.querySelector('#pick');
function show(){
  const [candidate,base] = pair.value.split('-');
  document.querySelectorAll('[data-pair]').forEach(el => el.hidden = el.dataset.pair !== pair.value);
  document.querySelectorAll('[data-id]').forEach(article => {
    article.hidden = article.dataset.id !== pick.value;
    if (article.hidden) return;
    article.querySelectorAll('[data-arm]').forEach(el => {
      const arm = el.dataset.arm;
      el.hidden = arm !== candidate && arm !== base;
      el.style.order = arm === candidate ? 2 : 1;
      el.classList.toggle('candidate',arm === candidate);
    });
    article.querySelectorAll('[data-vote]').forEach(el =>
      el.classList.toggle('chosen',[candidate,base].includes(el.dataset.vote)));
  });
  document.querySelector('#active').textContent = base + ' → ' + candidate;
}
pair.onchange = pick.onchange = show;
document.querySelectorAll('[data-step]').forEach(b => b.onclick = () => {
  pick.selectedIndex = (pick.selectedIndex + Number(b.dataset.step) + pick.length) % pick.length;
  show();
});
document.querySelectorAll('[data-pick]').forEach(b => b.onclick = () => {
  pair.value = b.dataset.pick;
  show();
  document.querySelector('#questions').scrollIntoView();
});
document.querySelectorAll('[data-question], [data-case]').forEach(b => b.onclick = () => {
  if (b.dataset.view) pair.value = b.dataset.view;
  pick.value = b.dataset.question || b.dataset.case;
  show();
  document.querySelector('#answers').scrollIntoView();
});
show();
"""


def stability(root):
    votes = json.loads((root / "repeat-votes.json").read_text())
    primary = json.loads((root / "votes.json").read_text())
    runs = json.loads((root / "repeat.json").read_text())
    affected = {int(r["qid"].split("_")[-1]) for r in runs if not r["exact"]}
    targets = {f"{q}.{i}" for q in affected for i in range(1, 5)}
    if any(set(v) != targets for v in votes.values()):
        raise ValueError("Mismatch in repeat targets")
    for arm in "ACD":
        if any(votes[arm][i]["both"] != primary[arm][i]["both"] for i in targets):
            raise ValueError("Reassessment changed an original score")
    rows = []
    for arm in "CD":
        copies = [r for r in runs if r["arm"] == arm]
        counts = [sum(v["both"] for v in votes[k].values()) for k in (arm, arm+"1", arm+"2")]
        rows.append([arm, f"{sum(r['exact'] for r in copies)}/{len(copies)}",
                     *(f"{n}/{len(targets)}" for n in counts)])
    return f"""
    <h3>Repeatability on the same evidence</h3>
    <p>We reran just the editing stage twice for each of 12 fixed answers. Exact matches include
    sentence text and ordered citations. Two fresh masked AI readers checked the five questions where
    at least one output changed (03, 05, 06, 07, 11). Their scores for the original answers matched
    the first panel on every target in that subset. A scored 11/20.</p>
    {table(["Arm", "Exact repeats", "Original", "Repeat 1", "Repeat 2"], rows)}
    <p class="note">This post hoc check adds no new questions. All score changes came from 06.
    The separate sentence support audit covers the original run only.</p>"""


def build(root=ROOT):
    summary, book = [json.loads((root / f"{name}.json").read_text(encoding="utf-8"))
                     for name in ("summary", "notebook")]
    rows = check(summary, book)
    pairs = []
    for pair, title in PAIRS.items():
        new, base = pair.split("-")
        pairs.append(f'<option value="{pair}">{base} → {new} · {title}</option>')
    choices, articles = [], []
    for q in book["questions"]:
        title = q["question"]
        if len(title) > 65:
            title = title[:65] + "…"
        choices.append(f'<option value="{escape(q["id"])}">{escape(q["id"])} · {escape(title)}</option>')
        articles.append(question(q, rows[q["id"]]))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>MedHarness · W16 experiment notebook</title><style>{CSS}</style></head><body>
<header><div class="container"><div class="kicker">MedHarness &nbsp; / &nbsp; W16 &nbsp; / &nbsp; Offline research notebook</div>
<h1>Can an edit restore missing study context?</h1>
<p>Each answer starts with the same evidence and findings across five arms. Four variants try to
insert a missing condition or definition into a sentence about one paper. Cross-paper claims stay fixed.</p>
<p>These exploratory AI assessments have no human ratings or official competition score.</p>
<nav><a href="#results">Results</a><a href="#questions">Question explorer</a>
<a href="#dev">Development cases</a><a href="#method">Methods and prompts</a></nav></div></header>
<main><noscript>Enable JavaScript to compare answers and inspect individual questions.</noscript>
{overview(summary)}
<section>{stability(root)}</section>
<section id="questions">
<div class="kicker">02 &nbsp; Question explorer</div><h2>Where did coverage or support change?</h2>
<div class="controls"><label for="pair">Control → candidate</label><select id="pair">{"".join(pairs)}</select></div>
<p>Select any question to inspect the two answers. “Check edit” marks a candidate edit relative to A
that the support screen rated below full. Overreach flags refer to the entire candidate answer.</p>
{"".join(comparison(summary, p) for p in PAIRS)}
</section>
<div id="answers"><h2>Answer comparison · <span id="active"></span></h2>
<div class="controls"><button data-step="-1">Previous</button><select id="pick" aria-label="Question">{"".join(choices)}</select>
<button data-step="1">Next</button><a href="#questions">Change comparison</a></div>
{"".join(articles)}</div>
<section id="dev"><div class="kicker">03 &nbsp; Development cases</div><h2>Two retired questions from W14</h2>
<p>W14 Q7 concerns psoriasis trials and W14 Q9 concerns infantile colic. Both helped shape the edit rules.
Each compares the archived B2 answer with a D replay. Neither has new support ratings or contributes to the W16 totals.</p>
<p>The new W16_EXT_07 and W16_EXT_09 questions cover RSV prevention and telomerase, respectively.</p>
<p><b>Q7 · Which trial?</b> The earlier numeric rule rejected a candidate that used “phase 3”
where the article said “phase III”. A separate, explicit VOYAGE 2 candidate passed verification
but fell outside the final candidate pool. The retained percentages had source support.
The answer did not associate them with randomized withdrawal and retreatment. The replay links
the two findings to the article title (PMID 28057361).</p>
<p><b>Q9 · What counted as success?</b> An early candidate included the threshold. Its year was
absent from the cited excerpts. The numeric checks also treated a condition in Methods as an observed
rate and failed to match “at least a 50% reduction” to “≥50%”. The final sentence cited the definition
but only said “treatment success”. The replay adds the definition and preserves the risk ratio
and confidence interval (PMID 22981952).</p>
{"".join(dev_case(q) for q in book["dev"])}</section>
<section id="method"><div class="kicker">04 &nbsp; Methods and prompts</div><h2>What changed between arms?</h2>
<p>The 12 new questions include four named clinical, four open clinical and four basic science questions.
Each has four provisional targets hidden during answer generation. A uses two early recompositions on
fixed evidence and a confirmed recheck. Every variant starts from that same state.</p>
<ul><li><b>R</b> supplies the writer with existing findings and lines from the same reports.</li>
<li><b>B</b> adds a table that maps studies and findings to lines by role.</li>
<li><b>C</b> expresses the same relations as graph edges. F identifies a finding, P a paper and L a source line.</li>
<li><b>D</b> first asks which requested details are missing from those findings, then gives that plan to the graph writer.</li></ul>
<p>The writer can propose up to four insertions, one per finding. Each must preserve existing measurements,
use the same paper, pass automated checks and receive an affirmative verification. The measurement script checks
that final citations quote the sources verbatim. A verbatim excerpt can still fail to support a claim.</p>
<h3>Limits</h3>
<p>The shared baseline had one incomplete result-memory call on question 01. We retained that question in every arm.
This small sample cannot separate representation effects from token count, position or decoding.
It leaves cross-paper disagreement and answer ranking untested. The competition defaults stay unchanged.</p>
<h3>System prompts</h3>{prompts()}</section>
<footer>MedHarness · W16 · AI-generated biomedical text may contain errors. For research review only.</footer>
</main><script>{JS}</script></body></html>"""


if __name__ == "__main__":
    output = Path("data/w16/MedHarness-W16.html")
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(build(), encoding="utf-8")
