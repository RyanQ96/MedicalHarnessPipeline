"""Build MedHarness-W13.html from a compiled w13.json and optional notes.json."""
import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path

from scripts.w12_page import citation, f1, table

ARMS = {
    "A": "W12 candidate",
    "B": "S1 · up to 2",
    "V": "Static verification",
    "C": "Agent · up to 1",
    "D": "Agent · up to 2",
    "E": "Agent · up to 4",
}


def ratio(numerator, denominator):
    return f"{numerator / denominator:.2f}×" if denominator else "—"


def support(t):
    return f'{t["supported"] / t["sentences"]:.1%}' if t["sentences"] else "—"


def overview(report, targets):
    d, v = (report["totals"][key] for key in "DV")
    pair = report["pairs"]["D-V"]
    return f"""
    <div class="overline">Primary comparison &nbsp; / &nbsp; D vs V</div>
    <p>Give the agent up to two rounds after static verification (D) or keep the verified answer (V).</p>
    <div class="metrics">
      <div>Net fact hits<strong>{pair["net"]:+d}</strong>
        {pair["gained"]:d} gained · {pair["lost"]:d} lost</div>
      <div>D · Facts covered<strong>{d["hits"]:d} / {targets}</strong>V covered {v["hits"]:d} / {targets}</div>
      <div>D · Conflict F1<strong>{f1(d)}</strong>V scored {f1(v)}</div>
      <div>D · Full support<strong>{support(d)}</strong>V reached {support(v)}</div>
      <div>D · Tokens vs V<strong>{ratio(d["tokens"], v["tokens"])}</strong>
        {d["calls"]:,d} vs {v["calls"]:,d} calls</div>
    </div>"""


def activity(questions):
    counts = {a: Counter() for a in ARMS}
    for q in questions:
        for arm, panel in q["arms"].items():
            for event in panel["actions"]:
                if event["stage"] == "policy_decision":
                    counts[arm][event["action"]] += 1
                elif event["stage"] == "policy_edit":
                    counts[arm]["Edits accepted" if event["accepted"] else "Edits rejected"] += 1
    actions = sorted(set().union(*counts.values()))
    return table(["Action or outcome", *ARMS],
                 ([escape(key), *(str(counts[a][key]) for a in ARMS)] for key in actions))


def grounds(report):
    if "source_counts" not in report:
        return ""
    rows = []
    for arm in ARMS:
        c = report["source_counts"][arm]
        rows.append([arm, c.get("empty", 0), *[
            f'{c.get(k + "_full", 0)} / {c.get(k, 0)}' for k in ("single", "paired")]])
    support_table = table(["Arm", "Empty answers", "One paper", "Multiple papers"],
                          [[str(x) for x in r] for r in rows])
    decisions = []
    for n, counts in report["rounds"].items():
        decisions.append([n] + [str(counts.get(k, 0)) for k in
                               ("REREAD", "ADD", "COMPARE", "STOP", "accepted")])
    operations = table(["Round", "Reread", "Add", "Compare", "Stop", "Accepted"], decisions)
    return f"""<h3>Full support by citation count</h3>{support_table}
    <p class="small">The independent Qwen3 screen sees each sentence and its excerpts.
    Empty answers stay in fact and conflict scoring. They have no sentences to audit.</p>
    <h3>Which decisions changed the answer?</h3>{operations}
    <p class="small">Each decision appears once along the four-round trajectory. Stopped questions
    carry their previous answer forward. A reread uses the indexed abstract of a retrieved report.</p>"""


def results(report, targets):
    totals = report["totals"]
    scores, costs = [], []
    max_tokens = max(t["tokens"] for t in totals.values()) or 1
    for arm, name in ARMS.items():
        t = totals[arm]
        label = f'<span class="key">{arm}</span> {name}'
        hits, tokens = t["hits"], t["tokens"]
        scores.append([label, f'<meter max="{targets}" value="{hits:d}"></meter> {hits:d} / {targets}',
                       f'{t["split"]:d}', " / ".join(f"{t[k]:d}" for k in ("tp", "fp", "fn")), f1(t),
                       f'{t["supported"]:d} / {t["sentences"]:d} · {support(t)}', f'{t["overreach"]:d}'])
        costs.append([label, f'{t["calls"]:,d}',
                      f'<meter max="{max_tokens:d}" value="{tokens:d}"></meter> {tokens:,d}',
                      ratio(tokens, totals["V"]["tokens"]), ratio(tokens, totals["A"]["tokens"])])
    pairs = table(["Pair", "Net hits", "Gained", "Lost", "Wins / ties / losses", "Sign test p", "Leave one out"],
                  ([escape(name), f'{p["net"]:+d}', f'{p["gained"]:d}', f'{p["lost"]:d}',
                    " / ".join(f"{n:d}" for n in p["wtl"]), f'{p["p"]:.4g}',
                    " to ".join(f"{n:+d}" for n in p["leave_one_out"])]
                   for name, p in report["pairs"].items()))
    groups = table(["Group", "Questions", *ARMS, "D − V"],
                   ([escape(kind.replace("_", " ")), f'{s["n"]:d}', *(f'{s["hits"][a]:d}' for a in ARMS),
                     f'{s["difference"]["net"]:+d}'] for kind, s in report["strata"].items()))
    return f"""
    <section id="results">
      <h2>Six ways to answer the same questions</h2>
      <p>A is the W12 candidate. B uses the S1 policy for up to two rounds before verification.
      V applies static conflict-aware verification to A. C, D and E continue from V and record
      the cumulative results after at most one, two and four agent rounds.</p>
      {table(["Arm", "Fact hits", "Split votes", "TP / FP / FN", "Conflict F1",
              "Fully supported", "Overreach"], scores)}
      <p class="small">Both readers must credit a fact for a hit. Split votes earn zero.
      Full support and overreach are separate sentence audits.</p>
      <details><summary>How the conflict proxy works</summary>
        <p>Both readers must credit the relation for a true positive (TP). Any other explicit
        claim counts as a false positive (FP). A positive case without a joint hit also counts as
        a false negative (FN). One answer can incur both penalties. F1 = 2TP / (2TP + FP + FN).
        These judgments do not affect fact hits.</p>
      </details>
      {grounds(report)}
      <h3>Generation cost</h3>
      {table(["Arm", "Calls", "Tokens", "Tokens vs V", "Tokens vs A"], costs)}
      <p class="small">Each arm includes its full generation path, counting shared work,
      prompts and completions. The bars use the most expensive arm as the scale.</p>
      <details><summary>Recorded policy actions and edit outcomes</summary>
        {activity(report["questions"])}
        <p class="small">Counts include every decision on each path. C, D and E share earlier rounds.
        S1 prioritizes missing facets, then cited full texts, then counterevidence.</p>
      </details>
      <h3>Paired changes in fact coverage</h3>
      {pairs}
      <p class="small">Each pair compares the first arm with the second. Gains and losses count
      individual facts. Wins and losses count questions. The two-sided sign test excludes ties.
      The final column shows the range of net hits after removing one question at a time.</p>
      <details><summary>Fact hits by question group</summary>{groups}
        <p class="small">Groups overlap. Positive and negative refer to provisional conflict labels.</p>
      </details>
    </section>"""


def policy_event(event):
    if event["stage"] == "policy_decision":
        title = escape(event["action"])
        target = event.get("target")
        if target is not None and target != "":
            if not isinstance(target, str):
                target = json.dumps(target, ensure_ascii=False)
            title += f' · {escape(target)}'
    elif event["stage"] == "policy_edit":
        title = "Edit accepted" if event["accepted"] else "Edit rejected"
    else:
        raise ValueError("Unknown policy event")
    reason = escape(event.get("reason") or "")
    explanation = f"<p>{reason}</p>" if reason else ""
    return f'<li><b>Round {event["round"]:d} · {title}</b>{explanation}</li>'


def answer(arm, panel):
    decisions = "".join(policy_event(event) for event in panel["actions"])
    history = f'<ol class="events">{decisions}</ol>' if decisions else "<p>No policy actions recorded.</p>"
    sentences = []
    for sentence in panel["answer"]:
        refs = "".join(citation(panel["refs"][sid]) for sid in sentence["refs"])
        sources = (f'<details><summary>Cited excerpts ({len(sentence["refs"])})</summary>{refs}</details>'
                   if refs else "")
        if "support" in sentence:
            sources += (f'<details><summary>Sentence support · {escape(sentence["support"])}</summary>'
                        f'<p>{escape(sentence["reason"])}</p></details>')
        sentences.append(f'<li>{escape(sentence["text"])}{sources}</li>')
    for event in panel.get("audits", []):
        sides = "".join(f'<li>{escape(s["key"])} · {escape(s["claim"])}<br>'
                        f'{"Supported" if s["supported"] else "Flagged"} · {escape(s["reason"])}</li>'
                        for s in event["sides"])
        outcome = "Removed" if event["removed"] else "Retained"
        history += (f'<details><summary>Static comparison check · {outcome}</summary>'
                    f'<p>{escape(event["text"])}</p><ol>{sides}</ol><p>{escape(event["reason"])}</p></details>')
    body = f'<ol>{"".join(sentences)}</ol>' if sentences else "<p>No answer sentences.</p>"
    reviews = "".join(f'<p><b>Reader {escape(r.upper())} · {escape(v["label"])}</b> &nbsp; {escape(v["why"])}</p>'
                      for r, v in panel["readers"].items())
    return f"""
    <div data-answer="{arm}">
      <h3>{arm} · {ARMS[arm]}</h3>
      <p class="small">{panel["votes"].count(2)} / {len(panel["votes"])} facts hit &nbsp; · &nbsp;
      {panel["supported"]:d} / {panel["total"]:d} sentences fully supported &nbsp; · &nbsp;
      {panel["overreach"]:d} overreach &nbsp; · &nbsp; {panel["calls"]:d} calls &nbsp; · &nbsp;
      {panel["tokens"]:,d} tokens</p>
      <div class="columns">
        <div><h4>Answer and citations</h4>{body}</div>
        <div><h4>Policy actions</h4>{history}
          <h4>Conflict review · {escape(panel["relation"])}</h4>{reviews}
        </div>
      </div>
    </div>"""


def question(q):
    arms = q["arms"]
    if set(arms) != set(ARMS) or any(len(p["votes"]) != len(q["targets"]) for p in arms.values()):
        raise ValueError("Each W13 arm must have one vote count per target")
    votes = table(["Provisional fact", *ARMS],
                  ([f'n{i + 1} · {escape(target)}',
                    *(f'<span class="v{arms[a]["votes"][i]:d}">{arms[a]["votes"][i]:d}/2</span>' for a in ARMS)]
                   for i, target in enumerate(q["targets"])))
    conflicts = "".join(f'<p>{escape(c["left"])} ↔ {escape(c["right"])} · {escape(c["text"])}</p>'
                        for c in q["conflicts"])
    return f"""
    <article>
      <div class="overline">{escape(q["id"])} · {escape(q["kind"].replace("_", " "))} · {q["papers"]:d} papers</div>
      <h3>{escape(q["question"])}</h3>
      {"".join(answer(a, arms[a]) for a in ARMS)}
      <h3>Fact coverage across arms</h3>
      <div class="votes">{votes}</div>
      <p class="small">Cells show the number of readers who credited the fact. Only 2/2 earns a hit.</p>
      <p><b>{"Positive" if conflicts else "Negative"} conflict label</b> · {escape(q["contrast_reason"])}</p>
      {conflicts}
    </article>"""


def render(report, notes=None):
    questions = report["questions"]
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise ValueError("Expected distinct W13 questions")
    if notes is None:
        notes = report.get("notes", [])
    if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
        raise ValueError("Expected a list of notes")
    targets = sum(len(q["targets"]) for q in questions)
    references = sum(q["papers"] for q in questions)
    positive = sum(bool(q["conflicts"]) for q in questions)
    articles = "".join(question(q) for q in questions)
    options = "".join(f'<option>{escape(q["id"])} · {escape(q["question"])}</option>' for q in questions)
    buttons = "".join(f'<button type="button" value="{a}" aria-pressed="{str(a == "D").lower()}">'
                      f'{a} · {name}</button>' for a, name in ARMS.items())
    prompts = "".join(f'<details><summary>{escape(p["name"])}</summary><pre>{escape(p["text"])}</pre></details>'
                      for p in report["prompts"])
    observations = "".join(f"<li>{escape(note)}</li>" for note in notes)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MedHarness · W13 experiment notebook</title><style>{CSS}</style></head>
<body><header><div class="wrap">
<nav><b>MedHarness &nbsp; / &nbsp; W13</b>
<a href="#results">Results</a><a href="#inspect">Questions</a><a href="#prompts">Prompts</a></nav>
<h1>Can an agent improve a verified answer?</h1>
<p>{len(questions)} synthetic questions &nbsp; · &nbsp; {targets} target facts &nbsp; · &nbsp;
{positive} positive conflict cases &nbsp; · &nbsp; {references} reference papers</p>
{overview(report, targets)}
</div></header><main class="wrap">
<aside>Provisional labels and same-family AI reviews. The conflict proxy is unofficial.
No expert validation. For research only.</aside>
{f'<ul>{observations}</ul>' if observations else ""}
{results(report, targets)}
<section id="inspect"><h2>Question explorer</h2>
<p>Choose a question and an arm to inspect the policy decisions, cited passages and reader judgments.</p>
<div class="controls" hidden>
<label for="question">Question</label><select id="question">{options}</select>
<div role="group" aria-label="Answer arm">{buttons}</div>
</div>
{articles}
</section>
<section id="prompts"><h2>Prompt templates</h2>{prompts}</section>
</main><script>{SCRIPT}</script></body></html>
"""


SCRIPT = """
const picker = document.getElementById('question');
const buttons = document.querySelectorAll('.controls button');
const questions = document.querySelectorAll('article');
function selectQuestion() {
  questions.forEach((el, i) => el.hidden = i !== picker.selectedIndex);
}
function selectAnswer(arm) {
  buttons.forEach(b => b.setAttribute('aria-pressed', b.value === arm));
  document.querySelectorAll('[data-answer]').forEach(el => el.hidden = el.dataset.answer !== arm);
}
buttons.forEach(b => b.onclick = () => selectAnswer(b.value));
picker.onchange = selectQuestion;
selectQuestion();
selectAnswer('D');
document.querySelector('.controls').hidden = false;
"""

CSS = """
*{box-sizing:border-box}
:root{--ink:#173541;--deep:#123441;--green:#056a62;--mint:#9aead8;--edge:#d7e3e1;--pale:#edf5f3}
body{margin:0;background:#fafbf8;color:var(--ink);font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
.wrap{margin:auto;width:min(1130px,92%)}
header{padding:18px 0 32px;background:var(--deep);color:white}
nav{display:flex;gap:1.5em;align-items:center;flex-wrap:wrap;margin-bottom:28px;font-size:.92rem}
nav b{margin-right:auto}nav a,header .overline{color:var(--mint)}
.overline{font-size:.78rem;letter-spacing:.12em;color:var(--green);text-transform:uppercase;font-weight:700}
header .overline{border-top:1px solid #446067;margin-top:24px;padding-top:18px}
h1,h2,.metrics strong{font-family:Georgia,serif;font-weight:500;letter-spacing:-.03em;line-height:1.15}
h1{font-size:clamp(2.1rem,4.5vw,3.6rem);margin:.15em 0}
h2{font-size:clamp(1.8rem,3.5vw,2.45rem);margin:0 0 .35em}
h3{font-size:1.2rem;line-height:1.4;margin:1.6em 0 .35em}
h4{font-size:1rem;color:var(--green);margin:1em 0 .35em}
p{margin:.55em 0;max-width:90ch}
.metrics{display:grid;grid-template-columns:repeat(5,1fr);gap:1em;margin-top:20px}
.metrics div{border-left:2px solid #53988f;padding-left:14px;color:#d1e6e8;font-size:.92rem}
.metrics strong{display:block;font-size:clamp(1.9rem,3vw,2.65rem);margin:.12em 0;color:white}
.metrics div:first-child strong{color:var(--mint)}
aside{padding:12px 16px;margin:24px 0;background:#fff2d9;border-left:4px solid #bb7f20;font-size:.95rem}
section{margin:40px 0 52px;scroll-margin-top:22px}
.small{font-size:.9rem;color:#4a626a}
.scroll{overflow-x:auto;margin:16px 0 10px;border:1px solid var(--edge);border-radius:10px;background:white}
table{border-collapse:collapse;width:100%;font-size:.9rem;font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{text-align:right;border-bottom:1px solid var(--edge);padding:11px 13px}
th:first-child{text-align:left;position:sticky;left:0;background:white}
thead th,thead th:first-child{background:var(--pale);font-size:.85rem}
tbody tr:last-child>*{border-bottom:none}
tbody tr:hover>*{background:#f3faf8}
meter{width:72px;vertical-align:middle;margin-right:8px}
meter::-webkit-meter-optimum-value{background:var(--green)}
.key,.votes span{display:inline-block;background:var(--pale);border-radius:5px;padding:3px 7px;text-align:center}
.key{min-width:26px;margin-right:.45em;color:var(--green)}
.votes th:first-child{width:100%;min-width:13em;white-space:normal;font-weight:500}
.votes .v2{color:white;background:var(--green)}.votes .v1{background:#fff2d9}
summary,a{color:var(--green);cursor:pointer;font-weight:600;text-underline-offset:4px}
details{padding:.5em 0}
.controls{background:var(--pale);padding:16px;border-radius:12px;margin:22px 0}
select,button{font:inherit;background:white;color:inherit;padding:10px;border:1px solid #9db7b5;border-radius:8px;cursor:pointer}
select{width:100%;margin:5px 0 12px;text-overflow:ellipsis}
[role=group]{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px}
button{font-size:.9rem;padding:10px 4px}button:hover{border-color:var(--green)}
button[aria-pressed=true]{color:white;background:var(--green);border-color:var(--green)}
article h3{margin-top:.5em}
[data-answer]{padding:20px;margin:22px 0;border:1px solid var(--edge);border-radius:12px;background:white}
.columns{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,2fr);gap:28px;border-top:1px solid var(--edge);margin-top:18px}
.columns>div:last-child{font-size:.95rem}
ol,ul{padding-left:1.35em}li{margin:.65em 0;padding-left:4px}
.events{list-style:none;padding:0}
.events li,blockquote{padding:12px 14px;background:var(--pale);margin:10px 0;border-left:3px solid var(--green)}
.events p{margin:.3em 0 0}footer{margin-top:8px;font-size:.9rem}
#prompts details{border-bottom:1px solid var(--edge);padding:.85em 0}
pre{background:var(--pale);padding:16px;white-space:pre-wrap;font: .9rem/1.6 monospace}
@media(max-width:1000px){
  .metrics{grid-template-columns:repeat(3,1fr)}[role=group]{grid-template-columns:repeat(3,minmax(0,1fr))}
  .columns{grid-template-columns:1fr;gap:0}
}
@media(max-width:620px){
  body{font-size:15px}nav{gap:.9em;margin-bottom:18px}nav b{flex-basis:100%}
  .metrics,[role=group]{grid-template-columns:repeat(2,minmax(0,1fr))}.metrics div{padding-left:9px}
  .metrics div:first-child{grid-column:1/-1}
  .controls,[data-answer]{padding:12px}button{font-size:.85rem}
  th,td{padding:9px}meter{display:none}
  .votes td{padding:4px}.votes th:first-child{min-width:9em}.votes span{padding:3px 4px}
}
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    report = json.loads((root / "w13.json").read_text(encoding="utf-8"))
    notes_path = root / "notes.json"
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.exists() else None
    (root / "MedHarness-W13.html").write_text(render(report, notes), encoding="utf-8")


if __name__ == "__main__":
    main()
