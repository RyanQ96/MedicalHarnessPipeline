"""Two verifier-only panels. W19B changed the design after the W19 results."""

from html import escape
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[1] / "results"
PANELS = {
    "19": {
        "label": "Verification",
        "title": "Can verification preserve study identity?",
        "design": (
            "W19 tests the original design on six team questions. M gives the evidence locator "
            "report metadata and separately checks for mismatched publication years. I can replace "
            "a leading date with a study description supported by the cited paper."
        ),
        "arms": {
            "A": "Existing verifier",
            "M": "Report metadata and year check",
            "I": "M + study description",
            "P": "I + decimal normalization",
        },
    },
    "19B": {
        "label": "Revised test",
        "title": "Can an independent methods description identify the study?",
        "design": (
            "After W19 we revised the design and tested six new team questions on different reports. "
            "M checks publication years separately and keeps metadata out of the evidence locator. "
            "I independently extracts a study description from the methods to replace a leading date."
        ),
        "arms": {
            "A": "Existing verifier",
            "M": "Separate year check only",
            "I": "M + independent methods description",
            "P": "I + decimal normalization",
        },
    },
}
FIELDS = (
    "sentences",
    "supported",
    "both",
    "grounded",
    "tokens",
    "readbacks",
    "empty",
    "overreach",
    "study_descriptors",
    "usable_descriptors",
    "identity",
    "narrow",
    "omit",
)


def _check_claims(qid, key, arm, stats=None):
    answer, refs = arm["answer"], arm["refs"]
    for s in answer:
        if (
            not s["text"]
            or not s["spans"]
            or any(not refs[sid]["excerpt"] for sid in s["spans"])
        ):
            raise ValueError(f"Incomplete citation at {qid}/{key}")
    if stats is not None and (
        len(answer) != stats["sentences"]
        or (not answer) != stats["empty"]
        or sum(s["support"] == "full" for s in answer) != stats["supported"]
        or sum(s["overreach"] for s in answer) != stats["overreach"]
        or stats["usable_descriptors"] > stats["study_descriptors"]
    ):
        raise ValueError(f"Output mismatch at {qid}/{key}")


def load(panel="19"):
    """Reconcile the independent scorecard, citations and rendered notebook."""
    folder = RESULTS / ("w" + panel.lower())
    questions = json.loads((folder / "notebook.json").read_bytes())["questions"]
    summary = json.loads((folder / "summary.json").read_bytes())
    rows, totals = summary["rows"], summary["totals"]
    arms = PANELS[panel]["arms"]
    if len(questions) != 6 or totals.keys() != arms.keys():
        raise ValueError(f"W{panel} requires six questions and four methods")
    for i, (q, row) in enumerate(zip(questions, rows, strict=True), 1):
        qid = f"W{panel}_EXT_{i:02}"
        if (
            q["id"] != qid
            or row["qid"] != qid
            or not q["question"]
            or len(q["targets"]) != 2
            or q["arms"].keys() != {"F", *arms}
            or len(q["arms"]["F"]["answer"]) != 2
        ):
            raise ValueError(f"Notebook mismatch at {qid}")
        _check_claims(qid, "F", q["arms"]["F"])
        for key in arms:
            score = row[key]
            _check_claims(qid, key, q["arms"][key], score)
            credited = set(score["credited"])
            if (
                not credited <= {f"{i}.1", f"{i}.2"}
                or len(credited) != len(score["credited"])
                or len(credited) != score["both"]
                or not 0 <= score["grounded"] <= score["both"]
            ):
                raise ValueError(f"Target mismatch at {qid}/{key}")
    for arm in arms:
        for key in FIELDS:
            if sum(row[arm][key] for row in rows) != totals[arm][key]:
                raise ValueError(f"W{panel} {arm} {key} total mismatch")
    return questions, summary


def scorecards():
    """Confirm that fixed inputs use distinct reports, then keep both studies separate."""
    records, seen = {}, set()
    for panel, spec in PANELS.items():
        questions, summary = load(panel)
        reports = {
            sid.split("#")[0]
            for q in questions
            for s in q["arms"]["F"]["answer"]
            for sid in s["spans"]
        }
        if len(reports) != 12 or seen.intersection(reports):
            raise ValueError(f"W{panel} requires 12 distinct new reports")
        seen.update(reports)
        rows = [
            dict(row, question=q["question"], targets=q["targets"])
            for q, row in zip(questions, summary["rows"], strict=True)
        ]
        records[panel] = dict(
            **spec,
            kind="component",
            panel="W" + panel,
            n=len(rows),
            facts=len(rows) * 2,
            totals=summary["totals"],
            rows=rows,
        )
    return records


def _case(q, row, arms):
    """Render the common input, shortlisted pair and optional target decisions."""
    from scripts.w17_page import details, excerpts, sentence

    fixed = q["arms"]["F"]
    inputs = "".join(
        f'<div class="finding"><b>Input {j}</b><p class="claim">{escape(s["text"])}</p>'
        + details("Cited excerpts", excerpts(s["spans"], fixed["refs"]))
        + "</div>"
        for j, s in enumerate(fixed["answer"], 1)
    )
    targets = ""
    if row:
        i = int(q["id"].split("_")[-1])
        items = []
        for j, target in enumerate(q["targets"], 1):
            badges = []
            for key in arms:
                hit = f"{i}.{j}" in row[key]["credited"]
                text = "credited" if hit else "missed"
                badges.append(f'<span class="v{2 if hit else 0}">{key} · {text}</span>')
            items.append(
                f'<li>{escape(target)}<div class="credits">{" ".join(badges)}</div></li>'
            )
        targets = f"""<h4>Provisional targets</h4>
        <p class="note">Credit requires agreement from both AI readers. A missed target may have one or zero votes.</p>
        <ol>{"".join(items)}</ol>"""
    columns = []
    for key, label in arms.items():
        arm = q["arms"][key]
        stats = row[key] if row else arm["stats"]
        lines = "".join(
            sentence(j, s, arm["refs"]) for j, s in enumerate(arm["answer"], 1)
        )
        full = (
            f'{stats["supported"]}/{stats["sentences"]} fully supported'
            if lines
            else "No sentences"
        )
        actions = " · ".join(
            f"{escape(k)} {escape(v)}" for k, v in arm["actions"].items()
        )
        columns.append(
            f'<div data-arm="{key}"><h4>{key} · {label}</h4>'
            f'<small>{full} · {stats["readbacks"]} rereads · {stats["tokens"]:,} tokens</small>'
            f'<p class="note">{actions}</p>'
            + (lines or '<p class="warn">Empty output</p>')
            + "</div>"
        )
    return f"""<h3>{escape(q["question"])}</h3>
        <h4>F · Fixed input for every method</h4>{inputs}
        {targets}<h3>Verified outputs</h3>
        <p class="note">A1, A2 and subsequent labels follow input order. Open a sentence to see the excerpts and the independent Qwen support check.</p>
        <div class="columns">{"".join(columns)}</div>"""


def notebook(panel="19"):
    from scripts.w17_page import CSS, JS

    spec = PANELS[panel]
    arms = spec["arms"]
    questions, summary = load(panel)
    choices, articles = [], []
    for i, (q, row) in enumerate(zip(questions, summary["rows"], strict=True), 1):
        qid = escape(q["id"])
        choices.append(
            f'<option value="{qid}">Q{i} · {escape(q["question"][:65])}…</option>'
        )
        articles.append(
            f'<article data-id="{qid}" hidden><div class="kicker">{qid}</div>'
            + _case(q, row, arms)
            + "</article>"
        )
    # The same historical input was replayed under each design. Keep it out of scorecards.
    regression = json.loads(
        (RESULTS / ("w" + panel.lower()) / "regression.json").read_bytes()
    )
    if (
        regression["qid"] != "W16_EXT_06"
        or not regression["excluded_from_totals"]
        or regression["arms"].keys() != {"F", *arms}
    ):
        raise ValueError(f"Unexpected W{panel} regression")
    for key, arm in regression["arms"].items():
        _check_claims(regression["qid"], key, arm, arm.get("stats"))
    choices.append('<option value="W16_EXT_06">W16 Q6 · Historical check only</option>')
    articles.append(
        '<article data-id="W16_EXT_06" hidden><div class="kicker">W16 Q6 · Historical check</div>'
        "<p>Only four claims from the original draft are replayed. This case has no coverage score "
        "and contributes nothing to the six-question totals.</p>"
        + _case(regression, None, arms)
        + "</article>"
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
    <title>W{panel} · Study identity in verification</title><style>{CSS}
    .credits{{display:flex;gap:6px;flex-wrap:wrap;margin-top:6px}}
    .credits span{{font-size:14px;padding:2px 7px;border-radius:4px}}</style></head><body>
    <main><section><div class="kicker">W{panel} · Component study</div>
    <h2>{spec["title"]}</h2>
    <p>{spec["design"]} P also recognizes middle dots as decimal points in percentages.
    All methods start with the same claims and citations within one panel.
    Compare methods within each panel. W19 and W19B use different reports and designs.</p>
    <div class="controls"><label for="pair">Comparison</label><select id="pair">
    <option value="M-A">A → M · {arms["M"]}</option>
    <option value="I-M">M → I · Study description</option>
    <option value="P-I">I → P · Percentage typography</option>
    <option value="I-A">A → I · Identity vs baseline</option>
    <option value="P-A">A → P · All changes vs baseline</option>
    <option value="P-M">M → P · Description and typography</option></select></div>
    <div class="controls"><button data-step="-1">Previous</button>
    <select id="pick" aria-label="Question">{"".join(choices)}</select>
    <button data-step="1">Next</button></div>
    <b id="active" aria-live="polite"></b> · Six team questions · Verification only</section>
    {"".join(articles)}</main><script>{JS}</script></body></html>"""
