"""Build the offline MedHarness-W14.html from w14.json and optional notes.json."""
import argparse
from html import escape
import json
from pathlib import Path

from scripts.w12_page import citation, f1, table
from scripts.w13_page import CSS, ratio, support

PATHS = {"B": "Fixed evidence", "C": "Fixed + memory",
         "D": "S1 replay", "E": "S1 + memory"}
ARMS = {"A": "W12 baseline", **{k + n: name for k, name in PATHS.items() for n in "12"}}


def overview(report, targets):
    e, a = (report["totals"][arm] for arm in ("E2", "A"))
    pair = report["pairs"]["E2-A"]
    return f"""
    <div class="overline">Primary comparison &nbsp; / &nbsp; E2 vs A</div>
    <p>Does giving S1 up to two extra rounds before verification improve coverage over the W12 baseline?</p>
    <div class="metrics">
      <div>Net fact hits<strong>{pair["net"]:+d}</strong>{pair["gained"]:d} gained · {pair["lost"]:d} lost</div>
      <div>E2 · Facts covered<strong>{e["hits"]:d} / {targets}</strong>A covered {a["hits"]:d} / {targets}</div>
      <div>E2 · Conflict F1<strong>{f1(e)}</strong>A scored {f1(a)}</div>
      <div>E2 · Full support<strong>{support(e)}</strong>A reached {support(a)}</div>
      <div>E2 · Tokens vs A<strong>{ratio(e["tokens"], a["tokens"])}</strong>
        {e["calls"]:,d} vs {a["calls"]:,d} calls</div>
    </div>"""


def rounds_with_text_changes(panel):
    """The runner's changed flag also captures citation changes with identical text."""
    previous = panel["initial"]
    for event in panel["rounds"]:
        yield event, event["draft"] != previous
        previous = event["draft"]


def round_gains(report):
    """Compare final answers at each budget. Count only events at the added round."""
    rows = []
    totals = report["totals"]
    for path in PATHS:
        for n, previous in ((1, "A"), (2, path + "1")):
            arm = path + str(n)
            pair = f"{arm}-{previous}"
            p = report["pairs"][pair]
            events = [(r, changed) for q in report["questions"]
                      for r, changed in rounds_with_text_changes(q["arms"][arm]) if r["round"] == n]
            drafts = [r for r, _ in events if r["action"] != "STOP"]
            changed = sum(visible for r, visible in events if r["action"] != "STOP")
            rows.append([pair, f'{p["net"]:+d}', f'{p["gained"]:d} / {p["lost"]:d}',
                         f'{totals[arm]["tokens"] - totals[previous]["tokens"]:+,d}',
                         f'{sum(r["new_docs"] for r in drafts)} / {sum(r["new_spans"] for r in drafts)}',
                         str(sum(r["hints"] for r in drafts)),
                         f'{changed} / {len(drafts)}',
                         str(len(events) - len(drafts))])
    return table(["Pair", "Net hits", "Gained / lost", "Δ tokens", "New docs / spans",
                  "With hints", "Text changed", "Stops"], rows)


def results(report, targets):
    totals = report["totals"]
    scores, costs, sources = [], [], []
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
                      ratio(tokens, totals["A"]["tokens"])])
        if "single_sentences" in t:
            sources.append([arm, f'{t["empty"]:d}', f'{t["false_alarms"]:d}',
                            *(f'{t[k + "_supported"]:d} / {t[k + "_sentences"]:d}' for k in ("single", "multi"))])
    pairs = table(["Pair", "Net hits", "Gained", "Lost", "Wins / ties / losses", "Sign test p", "Leave one out"],
                  ([escape(name), f'{p["net"]:+d}', f'{p["gained"]:d}', f'{p["lost"]:d}',
                    " / ".join(f"{n:d}" for n in p["wtl"]), f'{p["p"]:.4g}',
                    " to ".join(f"{n:+d}" for n in p["leave_one_out"])]
                   for name, p in report["pairs"].items()))
    groups = table(["Group", "Questions", *ARMS, "E2 − A"],
                   ([escape(kind.replace("_", " ")), f'{s["n"]:d}', *(f'{s["hits"][a]:d}' for a in ARMS),
                     f'{s["difference"]["net"]:+d}'] for kind, s in report["strata"].items()))
    return f"""
    <section id="results">
      <h2>What does each extra round buy?</h2>
      <p>Our hypothesis is that new evidence or early graph memory can improve an answer
      beyond simply drafting it again. A goes straight to the usual verification steps.
      The other arms add one or two rounds first. All arms finish with the same checks.</p>
      <ul>
        <li><b>B and C</b> write a fresh draft on fixed evidence each round, without seeing the previous
        answer. C also supplies early graph memory. Both run the full budget.</li>
        <li><b>E</b> uses W13’s S1 policy. It prioritizes missing aspects of the question, then full
        texts of cited studies, then counterevidence. It uses early graph memory after a search.</li>
        <li><b>D</b> replays E’s exact evidence actions with early memory switched off.
        If E stops early, D stops too.</li>
      </ul>
      {round_gains(report)}
      <p class="small">The first round compares with A. The second compares with one round on the same path.
      Fact gains, losses and token changes compare complete runs. Activity counts cover only the added round.
      Text changes count drafts whose wording differs from the previous draft, out of all new drafts.
      A stop produces no new draft. Earlier stops are counted only once.</p>
      <h3>How to read the comparisons</h3>
      <p>E2-A tests the whole policy. Compare C with B for early memory on fixed evidence, or E with D
      for memory given E’s actions. D is a replay, so it cannot tell us what an independent policy would
      choose without memory. D and E can stop early, making their budgets different from B and C in practice.
      Adding documents or changing a draft does not establish which step caused a final gain.</p>
      <h3>Final answers</h3>
      {table(["Arm", "Fact hits", "Split votes", "TP / FP / FN", "Conflict F1",
              "Fully supported", "Overreach"], scores)}
      <p class="small">A fact earns a hit only if both readers credit it. The independent sentence review
      checks support and overreach against the cited excerpts. Empty answers have no sentences to audit.</p>
      <details><summary>Conflict scoring and full support by number of cited papers</summary>
        <p>Both readers must credit a conflict for a true positive (TP). Other explicit claims count as
        false positives (FP). A positive case without joint credit is a false negative (FN). Both penalties
        can apply. F1 = 2TP / (2TP + FP + FN). False alarms count FP on negative cases only.</p>
        {table(["Arm", "Empty answers", "False alarms", "One paper", "Multiple papers"], sources) if sources else ""}
      </details>
      <h3>Generation cost</h3>
      {table(["Arm", "Calls", "Tokens", "Tokens vs A"], costs)}
      <p class="small">Every early Writer call ran afresh. Identical deterministic downstream requests could reuse a response. Each path counts its shared work, prompts and completions. Bars use the largest total.</p>
      <details><summary>All paired comparisons</summary>{pairs}
        <p class="small">The first arm is compared with the second. Gains and losses count individual facts.
        Wins and losses count questions. The two-sided sign test excludes ties. The last column shows the
        range of net hits after leaving out one question at a time. Treat secondary comparisons as exploratory.</p>
      </details>
      <details><summary>Fact hits by question group</summary>{groups}
        <p class="small">Groups overlap. Positive and negative refer to provisional conflict labels.</p>
      </details>
    </section>"""


def draft(lines):
    if not lines:
        return "<p>Empty draft.</p>"
    return "<ol>" + "".join(f"<li>{escape(line)}</li>" for line in lines) + "</ol>"


def history(panel):
    steps = [f'<details><summary>Initial draft</summary>{draft(panel["initial"])}</details>']
    for r, visible in rounds_with_text_changes(panel):
        title = f'Round {r["round"]:d} · {escape(r["action"])}'
        if r["target"]:
            title += " · " + escape(r["target"])
        if r["action"] == "STOP":
            steps.append(f"<p><b>{title}</b> · Previous draft retained.</p>")
            continue
        changed = "Draft changed" if visible else "Draft unchanged"
        if not visible and r["changed"]:
            changed = "Draft text unchanged · Other details changed"
        steps.append(f"""<details><summary>{title} · {changed}</summary>
        <p>{r["new_docs"]:d} new documents · {r["new_spans"]:d} new spans ·
        {"With" if r["hints"] else "Without"} memory hints · {r["prompt"]:,d} prompt tokens</p>
        {draft(r["draft"])}</details>""")
    if not panel["rounds"]:
        steps.append("<p>No extra rounds.</p>")
    return "".join(steps)


def sentence_review(sentence, refs):
    excerpts = "".join(citation(refs[sid]) for sid in sentence["refs"])
    scope = "Multiple papers" if sentence["cross"] else "One paper" if excerpts else "No papers"
    flag = " · Overreach flagged" if sentence.get("overreach") else ""
    return f"""<li>{escape(sentence["text"])}
      <details><summary>Independent review · {escape(sentence["support"])}{flag}</summary>
      <p>{escape(sentence["reason"])}</p></details>
      <details><summary>{scope} · Cited excerpts ({len(sentence["refs"])})</summary>{excerpts}</details></li>"""


def scope_review(panel):
    rows = panel.get("removed", [])
    if not rows:
        return ""
    body = "".join(f'<li><b>{escape(r["code"])}</b> · {escape(r["text"])}'
                   f'<details><summary>Cited excerpts</summary>{"".join(map(citation, r["sources"]))}</details></li>'
                   for r in rows)
    return f"""<details><summary>Excluded during scope review ({len(rows)})</summary>
    <p class="small">Two scope checks flagged these candidates. A flag can be mistaken.
    Another retained sentence may cover the same result. The text below was excluded from scoring.</p>
    <ol>{body}</ol></details>"""


def answer(arm, panel):
    sentences = "".join(sentence_review(s, panel["refs"]) for s in panel["answer"])
    body = f"<ol>{sentences}</ol>" if sentences else "<p>No answer sentences.</p>"
    reviews = "".join(f'<p><b>Reader {escape(r.upper())} · {escape(v["label"])}</b> &nbsp; {escape(v["why"])}</p>'
                      for r, v in panel["readers"].items())
    return f"""
    <div data-answer="{arm}">
      <h3>{arm} · {ARMS[arm]}</h3>
      <p class="small">{panel["votes"].count(2)} / {len(panel["votes"])} facts hit ·
      {panel["supported"]:d} / {panel["total"]:d} sentences fully supported ·
      {panel["overreach"]:d} overreach · {panel["calls"]:d} calls · {panel["tokens"]:,d} tokens</p>
      <div class="columns">
        <div><h4>Final answer and citations</h4>{body}</div>
        <div><h4>Before verification</h4>{history(panel)}{scope_review(panel)}
          <h4>Conflict review · {escape(panel["relation"])}</h4>{reviews}
        </div>
      </div>
    </div>"""


def question(q):
    arms = q["arms"]
    if set(arms) != set(ARMS) or any(len(p["votes"]) != len(q["targets"]) for p in arms.values()):
        raise ValueError("Each W14 arm must have one vote count per target")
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
      <div class="votes">{votes}</div>
      <p class="small">Each cell counts readers who credited the fact. Only 2/2 earns a hit.</p>
      <p><b>{"Positive" if conflicts else "Negative"} conflict label</b> · {escape(q["contrast_reason"])}</p>
      {conflicts}
      <div class="answers">{"".join(answer(a, arms[a]) for a in ARMS)}</div>
    </article>"""


def render(report, notes=None):
    questions = report["questions"]
    if not questions or len({q["id"] for q in questions}) != len(questions):
        raise ValueError("Expected distinct W14 questions")
    if notes is None:
        notes = report.get("notes", [])
    if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
        raise ValueError("Expected a list of notes")
    targets = sum(len(q["targets"]) for q in questions)
    references = sum(q["papers"] for q in questions)
    positive = sum(bool(q["conflicts"]) for q in questions)
    articles = "".join(question(q) for q in questions)
    options = "".join(f'<option>{escape(q["id"])} · {escape(q["question"])}</option>' for q in questions)
    buttons = "".join(f'<button type="button" value="{a}" aria-pressed="{str(a == "E2").lower()}">'
                      f'{a} · {name}</button>' for a, name in ARMS.items())
    prompts = "".join(f'<details><summary>{escape(p["name"])}</summary><pre>{escape(p["text"])}</pre></details>'
                      for p in report["prompts"])
    observations = "".join(f"<li>{escape(note)}</li>" for note in notes)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>MedHarness · W14 experiment notebook</title><style>{CSS}{EXTRA_CSS}</style></head>
<body><header><div class="wrap">
<nav><b>MedHarness &nbsp; / &nbsp; W14</b>
<a href="#results">Results</a><a href="#inspect">Questions</a><a href="#prompts">Prompts</a></nav>
<h1>Why might another draft help?</h1>
<p>{len(questions)} synthetic questions &nbsp; · &nbsp; {targets} target facts &nbsp; · &nbsp;
{positive} positive conflict cases &nbsp; · &nbsp; {references} reference papers</p>
{overview(report, targets)}
</div></header><main class="wrap">
<aside>Provisional labels and AI reviews. The conflict proxy is unofficial.
No expert validation. For research only.</aside>
{f'<ul>{observations}</ul>' if observations else ""}
{results(report, targets)}
<section id="inspect"><h2>Question explorer</h2>
<p>Inspect fact votes, drafts, cited passages and reader judgments. The digit in each arm gives its round budget.</p>
<div class="controls" hidden>
<label for="question">Question</label><select id="question">{options}</select>
<div role="group" aria-label="Answer arm">{buttons}</div>
<label><input type="checkbox" id="compare"> Show baseline A alongside the selected answer</label>
</div>
{articles}
</section>
<section id="prompts"><h2>Prompt templates</h2>{prompts}</section>
</main><script>{SCRIPT}</script></body></html>
"""


SCRIPT = """
const picker = document.getElementById('question');
const compare = document.getElementById('compare');
const buttons = document.querySelectorAll('.controls button');
const questions = document.querySelectorAll('article');
let arm = 'E2';
function update() {
  const paired = compare.checked && arm !== 'A';
  compare.disabled = arm === 'A';
  buttons.forEach(b => b.setAttribute('aria-pressed', b.value === arm));
  questions.forEach((q, i) => {
    q.hidden = i !== picker.selectedIndex;
    if (q.hidden) return;
    q.classList.toggle('paired', paired);
    q.querySelectorAll('[data-answer]').forEach(el => {
      el.hidden = el.dataset.answer !== arm && !(paired && el.dataset.answer === 'A');
    });
  });
}
buttons.forEach(b => b.onclick = () => { arm = b.value; update(); });
picker.onchange = compare.onchange = update;
update();
document.querySelector('.controls').hidden = false;
"""

EXTRA_CSS = """
[role=group]{grid-template-columns:repeat(3,minmax(0,1fr));margin-bottom:12px}
#compare{accent-color:var(--green)}
@media(min-width:1001px){
  .paired .answers{display:grid;grid-template-columns:1fr 1fr;gap:16px}
  .paired .columns{display:block}
}
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    report = json.loads((root / "w14.json").read_text(encoding="utf-8"))
    removed_path = root / "removed.json"
    if removed_path.exists():
        removed = json.loads(removed_path.read_text())
        for q in report["questions"]:
            for arm, panel in q["arms"].items():
                panel["removed"] = removed[q["id"]][arm]
    notes_path = root / "notes.json"
    notes = json.loads(notes_path.read_text(encoding="utf-8")) if notes_path.exists() else None
    (root / "MedHarness-W14.html").write_text(render(report, notes), encoding="utf-8")


if __name__ == "__main__":
    main()
