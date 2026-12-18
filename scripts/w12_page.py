"""Render an offline notebook from the compiled W12 report and notes."""
import argparse
from html import escape
import json
from pathlib import Path
import re

ARMS = dict(A="W11 D control", R="Raw excerpts", F="Flat second read",
            T="Study table", G="Linked graph")


def f1(t):
    numerator = 2 * t["tp"]
    denominator = numerator + t["fp"] + t["fn"]
    return f"{numerator / denominator:.3f}" if denominator else "—"


def table(headers, rows):
    """Cells are rendered HTML. Escape all free text at the call site."""
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in headers)
    body = "".join(f'<tr><th scope="row">{first}</th>' +
                   "".join(f"<td>{v}</td>" for v in rest) + "</tr>"
                   for first, *rest in rows)
    return (f'<div class="scroll" tabindex="0"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def results(summary, targets, references):
    totals = summary["totals"]
    scores, costs = [], []
    for arm, name in ARMS.items():
        t = totals[arm]
        label = f'<span class="key">{arm}</span> {name}'
        hits = t["hits"]
        scores.append([label, f'<meter max="{targets}" value="{hits:d}"></meter> {hits:d} / {targets}',
                       *(f"{t[k]:d}" for k in ("split", "tp", "fp", "fn")), f1(t),
                       f'{t["supported"]:d} / {t["sentences"]:d}', f'{t["overreach"]:d}'])
        costs.append([label, f'{t["old_ref"]:d} / {references}', f'{t["window_ref"]:d} / {references}',
                      f'{t["calls"]:d}', f'{t["tokens"]:,d}', f'{t["tokens"] / totals["A"]["tokens"]:.2f}×'
                      if totals["A"]["tokens"] else "—"])
    pairs = table(["Pair", "Net targets", "Gained", "Lost", "Wins / ties / losses",
                   "Sign test p", "Leave one out"],
                  ([escape(name), f'{p["net"]:+}', f'{p["gained"]:d}', f'{p["lost"]:d}',
                    " / ".join(f"{d:d}" for d in p["wtl"]), f'{p["p"]:.4g}',
                    " to ".join(f"{d:+}" for d in p["leave_one_out"])]
                   for name, p in summary["pairs"].items()))
    strata = table(["Group", "Questions", *ARMS, "G − A"],
                   ([escape(kind.replace("_", " ")), f'{s["n"]:d}', *(f'{s["hits"][a]:d}' for a in ARMS),
                     f'{s["difference"]["net"]:+}'] for kind, s in summary["strata"].items()))
    return f"""
    <section id="results">
      <h2>Five ways to synthesize the same evidence pool</h2>
      <p>A runs W11 D once. R, F, T and G reuse its upstream work, reopen the same eligible
      candidate pool and apply the same checks. R selects raw excerpts. F takes a flat second
      read. T organizes studies in a table. G links them in a graph.</p>
      {table(["Variant", "Target hits", "Split votes", "TP", "FP", "Misses", "Joint F1",
              "Fully supported", "Overreach"], scores)}
      <p class="small">Both readers must agree to credit a target. Split votes earn zero.
      Sentence support and overreach are separate audits.</p>
      <details open><summary>How the unofficial conflict proxy works</summary>
      <p>Both readers must mark the relation as a hit for a true positive (TP).
      Any other explicit claim counts as a false positive (FP). A positive case without a
      joint hit also counts as a miss (FN), so one answer can incur both penalties.
      Conservative joint F1 = 2TP / (2TP + FP + FN). Relation labels never change target credit.</p></details>
      <h3>Paired changes in target coverage</h3>
      {pairs}
      <p class="small">The first variant is compared with the second. Gains and losses count individual
      targets. Wins and losses in the paired sign test count questions, excluding ties.
      The last column gives the range of net changes after removing one question at a time.</p>
      <h3>Reference coverage and token cost</h3>
      {table(["Variant", "W11 prior 8", "Final window", "Calls", "Tokens", "Tokens vs A"], costs)}
      <p class="small">Reference hits count question–paper pairs. A keeps the W11 window.
      The other rows show coverage after reopening the pool. Tokens include prompts and completions
      for each full generation path. Shared work is counted in each path.</p>
      <details><summary>Target hits by group</summary>{strata}
      <p class="small">Groups overlap. Positive and negative refer to provisional conflict labels.</p></details>
    </section>"""


def citation(ref):
    title = escape(ref["title"])
    url = ref.get("url", "")
    if re.fullmatch(r"https://(?:pubmed\.ncbi\.nlm\.nih\.gov/\d+|pmc\.ncbi\.nlm\.nih\.gov/articles/PMC\d+)/", url):
        title = f'<a href="{escape(url)}" rel="noreferrer" target="_blank">{title}</a>'
    return f'<blockquote>{escape(ref["excerpt"])}<footer>{title}</footer></blockquote>'


def answer(arm, panel):
    sentences = []
    for sentence in panel["answer"]:
        refs = "".join(citation(panel["refs"][sid]) for sid in sentence["refs"])
        excerpts = f'<details><summary>Cited excerpts ({len(sentence["refs"])})</summary>{refs}</details>' if refs else ""
        sentences.append(f'<li>{escape(sentence["text"])}{excerpts}</li>')
    reviews = "".join(f'<p><b>Reader {escape(r.upper())} · {escape(v["label"])}</b> &nbsp; {escape(v["why"])}</p>'
                      for r, v in panel["readers"].items())
    return f"""
    <div data-answer="{arm}">
      <h3>{arm} · {ARMS[arm]}</h3>
      <p class="small">{panel["supported"]:d} / {panel["total"]:d} sentences fully supported
      &nbsp; · &nbsp; {panel["tokens"]:,d} tokens</p>
      <ol>{"".join(sentences)}</ol>
      <aside><b>Joint relation · {escape(panel["relation"])}</b>{reviews}</aside>
    </div>"""


def question(q):
    arms = q["arms"]
    votes = table(["Provisional target", *ARMS],
                  ([f'n{i + 1} · {escape(target)}',
                    *(f'<span class="v{arms[a]["votes"][i]:d}">{arms[a]["votes"][i]:d}/2</span>' for a in ARMS)]
                   for i, target in enumerate(q["targets"])))
    contrast = "".join(f'<p>{escape(c["left"])} ↔ {escape(c["right"])} · {escape(c["text"])}</p>'
                       for c in q["conflicts"])
    return f"""
    <article>
      <div class="eyebrow">{escape(q["id"])} · {escape(q["kind"].replace("_", " "))} · {q["papers"]:d} papers</div>
      <h3>{escape(q["question"])}</h3>
      <div class="votes">{votes}</div>
      <p><b>{"Positive" if contrast else "Negative"} conflict label</b> · {escape(q["contrast_reason"])}</p>
      {contrast}
      {"".join(answer(a, arms[a]) for a in ARMS)}
    </article>"""


def render(report, summary, notes):
    questions = report["questions"]
    if not questions or [r["qid"] for r in summary["rows"]] != [q["id"] for q in questions]:
        raise ValueError("Question list and summary rows must match")
    if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
        raise ValueError("Expected a list of notes")
    targets = sum(len(q["targets"]) for q in questions)
    references = sum(q["papers"] for q in questions)
    positive = sum(bool(q["conflicts"]) for q in questions)
    options = "".join(f'<option>{escape(q["id"])} · {escape(q["question"])}</option>' for q in questions)
    buttons = "".join(f'<button type="button" value="{a}" aria-pressed="{str(a == "G").lower()}">'
                      f'{a} · {name}</button>' for a, name in ARMS.items())
    observations = "".join(f"<li>{escape(note)}</li>" for note in notes)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MedHarness · W12 experiment notebook</title><style>{CSS}</style></head>
<body><header><div class="wrap">
<nav><b>MedHarness &nbsp; / &nbsp; W12</b><a href="#results">Results</a><a href="#inspect">Answers ↓</a></nav>
<div class="eyebrow">Experiment notebook &nbsp; · &nbsp; Evidence synthesis</div>
<h1>Does linking studies help?</h1>
<p>{len(questions)} synthetic questions &nbsp; · &nbsp; {targets} targets &nbsp; · &nbsp;
{positive} positive conflict cases &nbsp; · &nbsp; {references} reference pairs</p>
</div></header><main class="wrap">
<aside>Provisional gold labels and same-family AI reviews. The conflict proxy is unofficial.
No expert validation. For research only.</aside>
{f'<ul>{observations}</ul>' if observations else ""}
{results(summary, targets, references)}
<section id="inspect"><h2>Inspect an answer</h2>
<p>Each cell shows how many of the two readers credited that target. Choose a variant to read its
answer, check cited excerpts and compare the readers’ explanations.</p>
<div class="controls" hidden>
<label for="question">Question</label><select id="question">{options}</select>
<div role="group" aria-label="Answer variant">{buttons}</div>
</div>
{"".join(question(q) for q in questions)}
</section></main><script>{SCRIPT}</script></body></html>
"""


SCRIPT = """
const picker = document.querySelector('select');
const buttons = document.querySelectorAll('button');
const questions = document.querySelectorAll('article');
function selectAnswer(arm) {
  buttons.forEach(b => b.setAttribute('aria-pressed', b.value === arm));
  document.querySelectorAll('[data-answer]').forEach(el => el.hidden = el.dataset.answer !== arm);
}
function selectQuestion() {
  questions.forEach((el, i) => el.hidden = i !== picker.selectedIndex);
}
buttons.forEach(b => b.onclick = () => selectAnswer(b.value));
picker.onchange = selectQuestion;
selectQuestion();
selectAnswer('G');
document.querySelector('.controls').hidden = false;
"""

CSS = """
*{box-sizing:border-box}
:root{--ink:#132f39;--green:#006c63;--line:#d5e2df;--mist:#eef5f4}
body{margin:0;background:#fafbf8;color:var(--ink);font:16px/1.55 system-ui,sans-serif;overflow-wrap:anywhere}
.wrap{width:min(1120px,92%);margin:auto}
header{background:#103442;color:white;padding:20px 0 36px}
nav{display:flex;align-items:center;gap:1.3em;font-size:.9em;margin-bottom:38px}
nav b{margin-right:auto}nav a,header .eyebrow{color:#9ce4d3}
.eyebrow{font-size:.78rem;font-weight:700;text-transform:uppercase;letter-spacing:.12em;color:var(--green)}
h1,h2{font-family:Georgia,serif;font-weight:500;letter-spacing:-.03em;line-height:1.13}
h1{font-size:clamp(2.2rem,5vw,4.2rem);margin:.18em 0}
h2{font-size:clamp(1.8rem,4vw,2.5rem);margin:0 0 .35em}
h3{margin:1.6em 0 .45em;font-size:1.23rem;line-height:1.35}
p{margin:.55em 0;max-width:86ch}
aside{padding:14px 20px;margin:22px 0;background:#fcf0d8;border-left:4px solid #b5751b}
li{padding-left:5px;margin:.65em 0}ul,ol{padding-left:1.35em}
section{margin:42px 0 60px}
.scroll{overflow-x:auto;margin:16px 0 10px;border:1px solid var(--line);border-radius:10px;background:white}
table{border-collapse:collapse;width:100%;font-size:.9rem;font-variant-numeric:tabular-nums;white-space:nowrap}
th,td{padding:12px 14px;text-align:right;border-bottom:1px solid var(--line)}
th:first-child{text-align:left;position:sticky;left:0;background:white}
thead th,thead th:first-child{background:var(--mist);font-size:.85rem}
tbody tr:last-child>*{border-bottom:none}
tbody tr:hover>*{background:#f5faf8}
.key,.votes span{display:inline-block;background:var(--mist);border-radius:5px;padding:3px 7px;text-align:center}
.key{min-width:26px;margin-right:.45em;color:var(--green)}
.votes th:first-child{width:100%;min-width:14em;white-space:normal;font-weight:500}
.votes .v2{color:white;background:var(--green)}.votes .v1{background:#fcf0d8}
meter{width:65px;vertical-align:middle;margin-right:8px}
meter::-webkit-meter-optimum-value{background:var(--green)}
.small{font-size:.9rem;color:#49616a}
details{padding:.55em 0}summary,a{color:var(--green);font-weight:600;cursor:pointer}
select,button{font:inherit;color:inherit;background:white;border-radius:8px;border:1px solid #a0bdbc;padding:10px;cursor:pointer}
select{width:100%;margin:5px 0 12px;text-overflow:ellipsis}
button{margin:0 5px 7px 0;font-size:.92em}
button[aria-pressed=true]{color:white;background:var(--green);border-color:var(--green)}
.controls{padding:18px;background:var(--mist);border-radius:12px;margin:20px 0}
article h3{margin-top:.55em}
[data-answer]{margin-top:24px;background:white;padding:20px;border:1px solid var(--line);border-radius:12px}
[data-answer] aside,blockquote{background:var(--mist);margin:12px 0;padding:15px;border-left:3px solid var(--green)}
footer{margin-top:8px;font-size:.9rem}
@media(max-width:600px){
  body{font-size:15px}nav{gap:.75em}th,td{padding:9px}
  .controls,[data-answer]{padding:12px}button{font-size:.85rem}
  .votes td{padding:4px}.votes th:first-child{min-width:10em}
}
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    page = render(*(json.loads((root / name).read_text(encoding="utf-8"))
                    for name in ("w12.json", "summary.json", "notes.json")))
    (root / "MedHarness-W12.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
