"""Generate the GitHub reading view from the same frozen studies as the HTML."""

import argparse
from html import escape
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent
STUDIES = {
    "w11": ("2026-12-18", "Report-level graphs and correction", "W10 combined"),
    "w10": ("2026-12-17", "Paper-by-paper reading and merging", "W8 S55"),
    "w9": ("2026-12-17", "Selection and compression", "W8 S55"),
}


def metrics(data, arm):
    rows = [q["arms"][arm] for q in data["questions"]]
    return (
        sum(r["votes"].count(2) for r in rows),
        sum(len(r["votes"]) for r in rows),
        sum(r["supported"] for r in rows),
        sum(r["total"] for r in rows),
        sum(r["tokens"] for r in rows),
    )


def summary(data):
    lines = [
        "# MedHarness · Research dashboard",
        "**NIH SPARK · PubMed/PMC Task 2** &nbsp; | &nbsp; [Challenge notes](rules.md) · [Research plan](SPARK_v02.md) · [All experiments](results/) · [Expert calibration](calibration/README.md)",
        "**Read here on GitHub** for paired results and cases. For the interactive workflow, prompt inspector and run explorer, open [dashboard/index.html](dashboard/index.html), choose **Download raw file**, then open the saved file in a browser. No server or installation is required.",
        "## Paired experiments",
        "Each row uses different synthetic questions. Compare A and D **within** a row, not percentages across rows. Both AI readers had to credit a supported target. These are not official scores or clinician judgments.",
        "| Study | Change | Questions | A (baseline) | D | Net targets | Wins / ties / losses |\n| --- | --- | ---: | --- | ---: | ---: | ---: |",
    ]
    for study, (date, change, base) in STUDIES.items():
        d = data[study]
        a, n, *_ = metrics(d, "A")
        b = metrics(d, "D")[0]
        p = d["primary"]
        if b - a != p["net"]:
            raise ValueError(study)
        wtl = " / ".join(map(str, p["wtl"]))
        lines[
            -1
        ] += f'\n| [{study.upper()}](results/{date}-{study}.md) | {change} | {len(d["questions"])} | {base} · {a}/{n} | {b}/{n} | {b-a:+} | {wtl} |'
    d = data["w11"]
    p = d["primary"]
    lines += [
        "## W11 · What changed?",
        "The graph step added ten net targets. A correction pass added one more at higher cost, but also caused the only question-level regression. The next comparison needs equal generation budgets.",
        "| Stage | Credited targets | Fully supported sentences | Generation tokens |\n| --- | ---: | ---: | ---: |",
    ]
    for arm, title in [
        ("A", "W10 combined"),
        ("B", "Supplement named reports"),
        ("G", "Extract and verify a graph per paper"),
        ("D", "Correct rejected candidates"),
    ]:
        hit, n, s, m, t = metrics(d, arm)
        lines[-1] += f"\n| **{arm}** · {title} | {hit}/{n} | {s}/{m} | {t:,} |"
    lines += [
        f'D vs A: {p["gained"]} gains, {p["lost"]} losses; paired sign test p = {p["p"]:.4f}. Each arm includes the shared prefix. The citation check tests the sentence against its excerpts, not whether the paper fits the question.',
        "```mermaid\nflowchart LR\n  Q[Question] --> A[Retrieve and read]\n  A --> B[Supplement reports]\n  B --> G[Map each report]\n  Q --> P[Select findings]\n  G --> P --> V[Verify against quotes]\n  V -->|Accepted| M[Merge by ID]\n  V -->|Rejected| D[One correction]\n  D --> C[Recheck]\n  C -->|Accepted| M\n  Q --> M --> F[Answer]\n  F --> S[Citation support]\n  F --> T[Target coverage]\n```",
        "### Q9 · A supported statement can answer the wrong question",
        "The question specified **2024** screening studies. The merge still had the correct [2024 ECLIPSE report](https://pubmed.ncbi.nlm.nih.gov/38477985/) available. Instead it chose [a 2025 report](https://pubmed.ncbi.nlm.nih.gov/40455622/). The citation check accepted the new sentence, but coverage fell from 2/4 to 0/4. The merge saw the question and paper titles, not publication-year fields.",
        "| Blood-test sensitivity | G · 2024 | D · 2025 |\n| --- | ---: | ---: |\n| Colorectal cancer | 83.1% | 79.2% |\n| Advanced precancerous lesions | 13.2% | 12.5% |",
        "## Explore all 24 W11 questions",
        "Expand a question to compare target decisions and read the D answer with linked sources. **Yes** = both AI readers credited the target. **Split** = one reader only, no credit. [Frozen protocol](results/w11-protocol.md) · [Full paired table](results/w11/paired.csv) · [Evidence audit](results/w11/audit.json)",
    ]
    for i, q in enumerate(d["questions"], 1):
        arms = q["arms"]
        label = escape(q["question"].split("?")[0])
        label = label[:113] + "…" if len(label) > 113 else label + "?"
        card = [
            f'<details>\n<summary><b>Q{i} · {arms["A"]["votes"].count(2)} → {arms["D"]["votes"].count(2)} / 4</b> · {label}</summary>',
            escape(q["question"]),
            "| Provisional target | A | G | D |\n| --- | --- | --- | --- |",
        ]
        for j, target in enumerate(q["targets"]):
            votes = " | ".join(
                ["No", "Split", "Yes"][arms[k]["votes"][j]] for k in "AGD"
            )
            clean = escape(target).replace("|", "&#124;")
            card[-1] += f"\n| {clean} | {votes} |"
        card.append("**D · recorded answer**")
        answer = arms["D"]
        for s in answer["answer"]:
            links = list(dict.fromkeys(answer["refs"][r]["url"] for r in s["refs"]))
            if not all(
                u.startswith(
                    (
                        "https://pubmed.ncbi.nlm.nih.gov/",
                        "https://pmc.ncbi.nlm.nih.gov/",
                        "https://www.ncbi.nlm.nih.gov/",
                    )
                )
                for u in links
            ):
                raise ValueError(links)
            card.append(
                escape(s["text"])
                + " "
                + " ".join(f"[Source {j}]({url})" for j, url in enumerate(links, 1))
            )
        card.append("</details>")
        lines.append("\n\n".join(card))
    lines += [
        "## Expert calibration",
        "The [offline pilot](calibration/README.md) separates candidate verification, citation support, target coverage and study scope. Send only the blind review form to reviewers. Do not post completed reviews in this repository.",
        "[Dashboard maintenance](dashboard/README.md) · Generated with `python3 docs/dashboard/github_view.py`.",
    ]
    return "\n\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    page = summary(
        {k: json.loads((HERE / f"src/{k}.json").read_text()) for k in STUDIES}
    )
    target = DOCS / "README.md"
    if args.check:
        if target.read_text() != page:
            raise SystemExit("Refresh docs/README.md")
    else:
        target.write_text(page)
    print("Verified GitHub summary:", page.count("<details>"), "questions")
