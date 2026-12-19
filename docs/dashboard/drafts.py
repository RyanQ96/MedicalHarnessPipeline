"""W18 reuses W17 questions, with one or three archived drafts per condition."""

from html import escape
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARMS = {
    "A3": "Baseline · three drafts",
    "A1": "Baseline · one draft",
    "R3": "Early graph · three drafts",
    "R1": "Early graph · one draft",
}


def questions():
    """Check the W18 notebook against the original cohort and the paired scorecard."""
    folder = ROOT / "docs/results/w18"
    records = json.loads((folder / "notebook.json").read_bytes())["questions"]
    rows = json.loads((folder / "summary.json").read_bytes())["rows"]
    gold = (ROOT / "eval/w17_extension_gold.jsonl").read_text().splitlines()
    for i, (question, row, line) in enumerate(zip(records, rows, gold, strict=True), 1):
        g = json.loads(line)
        if (
            question["id"] != g["qid"]
            or row["qid"] != g["qid"]
            or question["question"] != g["question"]
            or question["targets"] != [n["text"] for n in g["nuggets"]]
            or question["arms"].keys() != ARMS.keys()
        ):
            raise ValueError(f"W18 notebook mismatch at question {i}")
        for arm, result in question["arms"].items():
            votes, answer = result["votes"], result["answer"]
            credit = [f"{i}.{j}" for j, v in enumerate(votes, 1) if v == 2]
            if (
                len(votes) != 4
                or set(votes) - {0, 1, 2}
                or sorted(credit) != sorted(row[arm]["credited"])
                or votes.count(1) != row[arm]["split"]
                or len(answer) != row[arm]["sentences"]
                or (not answer) != row[arm]["empty"]
                or sum(r["support"] == "full" for r in answer) != row[arm]["supported"]
                or any(not r["spans"] for r in answer)
            ):
                raise ValueError(f"W18 answer mismatch at question {i} in {arm}")
        yield question, row


def notebook():
    """Reuse the W17 offline controls and per-sentence evidence display."""
    from scripts.w17_page import CSS, JS, sentence

    choices, articles = [], []
    for i, (q, row) in enumerate(questions(), 1):
        qid = escape(q["id"])
        choices.append(f'<option value="{qid}">Q{i} · {escape(q["question"][:65])}…</option>')
        targets, columns = [], []
        for n, text in enumerate(q["targets"]):
            scores = []
            for arm in ARMS:
                vote = q["arms"][arm]["votes"][n]
                scores.append(
                    f'<span data-vote="{arm}" data-n="{vote}" class="v{vote}">{arm} · {vote}/2</span>'
                )
            targets.append(
                f'<li><div class="votes">{"".join(scores)}<b class="change"></b></div>{escape(text)}</li>'
            )
        for arm, label in ARMS.items():
            a, stats = q["arms"][arm], row[arm]
            lines = "".join(sentence(j, s, a["refs"]) for j, s in enumerate(a["answer"], 1))
            support = f'{stats["supported"]}/{stats["sentences"]} fully supported' if lines else "No sentences"
            columns.append(
                f'<div data-arm="{arm}"><h4>{arm} · {label}</h4>'
                f'<small>{stats["tokens"]:,} logical tokens · {support}</small>'
                + (lines or '<p class="warn">Empty answer</p>') + "</div>"
            )
        articles.append(f"""<article data-id="{qid}" hidden>
        <div class="kicker">W18 replay · {qid}</div><h3>{escape(q["question"])}</h3>
        <h4>Target votes</h4><p class="note">Outlines mark the selected pair.
        Both AI readers must agree for a target to earn credit.</p>
        <ol>{"".join(targets)}</ol><h3>Final answers and evidence</h3>
        <p class="note">Open a sentence review to inspect its excerpts and Qwen’s support judgment.</p>
        <div class="columns">{"".join(columns)}</div></article>""")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>W18 · One draft or three?</title><style>{CSS}</style></head><body>
    <main><section><div class="kicker">W18 · Development replay</div>
    <h2>Three drafts → one draft</h2>
    <p>The writer saw the same question and evidence each time. Compare the last valid draft
    from three attempts with the first attempt alone. Both paths reran the later steps,
    including retrieval and verification. Identical requests shared results, with each path
    charged its full logical token cost. Both pairs reuse the same 12 W17 questions.</p>
    <div class="controls"><label for="pair">Comparison</label><select id="pair">
    <option value="A1-A3">Baseline · A3 → A1</option>
    <option value="R1-R3">Early graph · R3 → R1</option></select></div>
    <div class="controls"><button data-step="-1">Previous</button>
    <select id="pick" aria-label="Question">{"".join(choices)}</select>
    <button data-step="1">Next</button></div>
    <b id="active" aria-live="polite"></b> · Provisional AI judgments</section>
    {"".join(articles)}</main><script>{JS}</script></body></html>"""
