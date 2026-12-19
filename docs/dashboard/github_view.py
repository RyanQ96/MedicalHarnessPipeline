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


def verification_study(data):
    """Render only component measurements. Link all inputs and verified claims."""
    panel = data["panel"]
    stem = panel.lower()
    lines = [
        f"## {panel} · {data['title']}",
        data["design"] + " P also treats a middle dot in a percentage as a decimal point.",
        "The four methods see identical input claims and citations within this panel. "
        "Each question has two provisional targets. This study isolates verification. "
        "Compare methods within each panel because the reports and designs differ.",
        "| Verifier | Coverage | Grounded | Full citation support | Overreach | Empty | Rereads | Tokens |\n"
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm, label in data["arms"].items():
        t = data["totals"][arm]
        full = f"{t['supported']}/{t['sentences']}" if t["sentences"] else "—"
        lines[-1] += (
            f"\n| **{arm}** · {label} | {t['both']}/{data['facts']} | {t['grounded']}/{data['facts']} "
            f"| {full} | {t['overreach']} | {t['empty']} | {t['readbacks']} | {t['tokens']:,} |"
        )
    lines.extend([
        "Coverage counts targets credited by both AI readers. Grounded counts credited targets "
        "that also passed the citation check. Full support and overreach count sentences. "
        "An empty output contributes no sentences. Rereads and tokens cover verification alone.",
        "Each method receives twelve claims. A dash means no study description was attempted. "
        "Identity counts successful replacements.",
        "| Verifier | Usable descriptions / attempts | Identity | Narrowed | Omitted |\n"
        "| --- | ---: | ---: | ---: | ---: |",
    ])
    for arm in data["arms"]:
        t = data["totals"][arm]
        usable = f"{t['usable_descriptors']}/{t['study_descriptors']}" if t["study_descriptors"] else "—"
        lines[-1] += f"\n| **{arm}** | {usable} | {t['identity']} | {t['narrow']} | {t['omit']} |"
    lines.extend([
        "Open a question to compare the **F** input and all four outputs with their citations. "
        "The table shows the number of targets credited out of two.",
        f"| {panel} team question | A | M | I | P |\n| --- | ---: | ---: | ---: | ---: |",
    ])
    for n, row in enumerate(data["rows"], 1):
        question = escape(row["question"]).replace("|", "&#124;").replace("\n", " ")
        values = " | ".join(str(row[k]["both"]) for k in data["arms"])
        lines[-1] += f"\n| [Q{n}](questions/{panel}/{row['qid']}.md) · {question} | {values} |"
    lines.append(
        f"[Study report](results/2026-12-19-w19.md) · [Protocol](results/{stem}-protocol.md) · "
        f"[Scores](results/{stem}/summary.json) · [Inputs, outputs and citations](questions/README.md#{stem}-verification-study) · "
        f"[W16 Q6 replay, excluded from scores](results/{stem}/regression.json)"
    )
    return lines


def recent():
    from drafts import ARMS
    from rounds import aggregate

    archive = aggregate()

    current = archive["18"]
    text = [
        *verification_study(archive["19"]),
        *verification_study(archive["19B"]),
        "## W18 · Does the first draft suffice?",
        "On the same 12 W17 development questions, compare three early drafts against one. "
        "The three-draft path uses the last valid attempt. The one-draft path uses the first attempt from that sequence. "
        "Both paths reran the later steps, including retrieval and verification.",
        "| W18 method | Two-reader coverage | Full citation support | Cross-paper full | Empty | Logical tokens |\n| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm, label in ARMS.items():
        row = current["totals"][arm]
        text[-1] += (
            f"\n| **{arm}** · {label} | {row['both']}/48 | {row['supported']}/{row['sentences']} | "
            f"{row['multi_supported']}/{row['multi_sentences']} | {row['empty']} | {row['tokens']:,} |"
        )
    text.append(
        "Compare A3 → A1 for the baseline and R3 → R1 for the early graph. Each path counts shared work in full. "
        "Matching deterministic requests shared model responses, so replay time cannot predict production latency. "
        "Both pairs address the same questions. Generalization needs a fresh cohort."
    )
    text.append(
        "[W18 study](results/2026-12-19-w18.md) · [Protocol](results/w18-protocol.md) · "
        "[Paired results](results/w18/summary.json) · [All answers and sources](questions/README.md#w17--12)"
    )
    text.extend([
        "## W17 · Early study context",
        "**Keep the current competition configuration.** In 12 new questions, the early graph gained five targets and lost two. It also left one answer empty, used 14.3% more generation tokens and reduced full citation support by 6.1 percentage points. A separate cross-paper check was inconclusive on all six sentences it examined.",
        "Open the English HTML at **W12–19B** for any pair of methods or **Notebooks** for the original prompts, recorded answers, checks and sources. For the W17 assignment, distribute only its [eight-item blind form](w17_review/review.html). [Review instructions and previous packets](calibration/README.md).",
        "| W17 method | Two-reader coverage | Full citation support | Cross-paper full | Empty | Tokens |\n| --- | ---: | ---: | ---: | ---: | ---: |",
    ])
    for arm, name in zip(
        "ACDRB",
        (
            "Frozen baseline",
            "Late graph",
            "Late graph with planning",
            "Early graph",
            "Early graph with audit",
        ),
    ):
        row = archive["17"]["totals"][arm]
        text[-1] += (
            f"\n| **{arm}** · {name} | {row['both']}/48 | {row['supported']}/{row['sentences']} | "
            f"{row['multi_supported']}/{row['multi_sentences']} | {row['empty']} | {row['tokens']:,} |"
        )
    text.extend(
        [
            "B vs A was the prespecified comparison. R and B produced identical answers. R beat A on four questions, tied on seven and lost on one (two-sided sign test p = 0.375). The two masked AI readers came from the same model family. These local scores await clinical review.",
            "All five gains used fully supported sentence groups. Three already had one reader vote in A. Three extra partial ratings came from Q7, Q10 and Q11, where target coverage did not change. Both paths began with the same 432 excerpts. Instructions, report context and links changed together, so this experiment cannot isolate the effect of the links.",
            "[W17 protocol](results/w17-protocol.md) · [Paired results](results/w17/paired.csv) · [Citation and evidence analysis](results/2026-12-19-pipeline.md)",
            "## Experiments since W11",
            "Compare methods within their cohort. W15 tested additions to frozen W14 answers. Its counts are incremental. Each linked report includes the study design and limits.",
            "| Round | Question | Comparison | Result |\n| --- | --- | --- | --- |",
        ]
    )
    for w, label, arms, lesson in (
        (
            19,
            "Can verification preserve study identity?",
            "M I P",
            "Component study on fixed claims with 12 targets",
        ),
        (
            "19B",
            "Can an independent methods description identify the study?",
            "M I P",
            "Revised verifier on six different questions",
        ),
        (
            18,
            "What changes when we keep the first draft?",
            "A3 A1 R3 R1",
            "Both pairs replay the W17 cohort",
        ),
        (
            17,
            "What changes when context arrives before writing?",
            "B",
            "Audit made no edits",
        ),
        (
            16,
            "Can a graph restore missing conditions?",
            "DC",
            "All four extra targets in C came from Q6",
        ),
        (
            15,
            "Can one recheck restore a useful claim?",
            "",
            "Three of four additions judged useful",
        ),
        (
            14,
            "Does repeating the writing step help?",
            "E2 B2",
            "B2 kept the input evidence fixed",
        ),
        (
            13,
            "When should a policy act?",
            "B D",
            "S1 and the late policy used different actions",
        ),
        (
            12,
            "Can a graph surface mixed evidence?",
            "G",
            "G found five of nine reference disagreements",
        ),
    ):
        week = 19 if w == "19B" else w
        link = f"results/2026-12-{19 if week>=17 else 18}-w{week}.md"
        data = archive[str(w)]
        t = data["totals"]
        if w == 15:
            z = next(
                r
                for r in t
                if (r["base"], r["stage"], r["selector"]) == ("A", "confirmed", "check")
            )
            comparison = f"A · recheck only, +{z['gain']} targets"
        else:
            key = "hits" if week < 15 else "both"
            names = list(arms) if w == 16 else arms.split()
            if w != 18:
                names.insert(0, "A")
            comparison = " · ".join(
                f"{arm} {t[arm][key]}/{data['facts']}" for arm in names
            )
        text[-1] += f"\n| [W{w}]({link}) | {label} | {comparison} | {lesson} |"
    for w, arms in ((17, "ARB"), (16, "ACD")):
        text.append(f"### W{w} · All 12 questions")
        text.append(
            "Expand any question for target votes and the recorded "
            + arms[1]
            + " answer. Yes requires two votes. Split means one vote and earns no credit. Each support label comes from an independent sentence-level screen."
        )
        qs = json.loads((DOCS / f"results/w{w}/notebook.json").read_text())["questions"]
        for n, q in enumerate(qs, 1):
            selected = q["arms"][arms[1]]
            short = escape(q["question"][:102]) + (
                "…" if len(q["question"]) > 102 else ""
            )
            scores = " → ".join(
                f'{a} {q["arms"][a]["votes"].count(2)}/4' for a in arms[:2]
            )
            block = [
                f"<details>\n<summary><b>Q{n} · {scores}</b> · {short}</summary>",
                escape(q["question"]),
                "| Reference target | "
                + " | ".join(arms)
                + " |\n| --- | --- | --- | --- |",
            ]
            for j, target in enumerate(q["targets"]):
                cells = " | ".join(
                    ["No", "Split", "Yes"][q["arms"][k]["votes"][j]] for k in arms
                )
                block[-1] += (
                    "\n| "
                    + escape(target).replace("|", "&#124;")
                    + " | "
                    + cells
                    + " |"
                )
            if not selected["answer"]:
                block.append(
                    "No sentence survived the final scope review. Citation support has no denominator."
                )
            for i, s in enumerate(selected["answer"], 1):
                links = {}
                for span in s["spans"]:
                    source = span.split("#")[0].split(":")[0]
                    if source.isdigit():
                        url = f"https://pubmed.ncbi.nlm.nih.gov/{source}/"
                    elif source.startswith("PMC") and source[3:].isdigit():
                        url = f"https://pmc.ncbi.nlm.nih.gov/articles/{source}/"
                    else:
                        raise ValueError(source)
                    links[source] = f"[{source}]({url})"
                block.append(
                    f"**{arms[1]} · S{i} · {s['support']}** "
                    + escape(s["text"])
                    + " "
                    + " · ".join(links.values())
                )
            block.append("</details>")
            text.append("\n\n".join(block))
    return text


def summary(data):
    lines = [
        "# MedHarness · Research dashboard",
        "**Context** · [Questions, answers & references](questions/README.md) · [Interactive report](dashboard/index.html) · [W19 and W19B results](results/2026-12-19-w19.md) · [Expert review](calibration/README.md)",
        "## Context",
        "NIH SPARK Task 2 asks for a written synthesis of biomedical research with evidence for each sentence. MedHarness searches a frozen PubMed and PMC collection. It retrieves studies, drafts an answer, checks individual claims against their sources and compares the results across papers.",
        "The [question library](questions/README.md) separates the six competition examples from 152 questions created by the research team. The [W19 study](questions/README.md#w19-verification-study) and [W19B follow-up](questions/README.md#w19b-verification-study) each use six additional questions to test verification in isolation. W19B tests a revised design on different reports. SPARK provided example answers and paper identifiers. The team prepared the individual scoring targets. Each system answer carries its own experiment label, which can differ from the question’s original round.",
        "**Within W19B**, coverage rose from 5/12 targets for A to 7/12 for I and P. Grounded coverage rose from 5/12 to 6/12. One sentence supporting a previously credited target now had only partial citation support. The verifier found usable study descriptions in 3 of 11 attempts across 12 reports.",
        "**For medical reviewers** start with the assigned blind form. W19 adds an [optional one-item citation check](w19_review/review.html) for independent review. No new full assignment is needed. The [W17](w17_review/review.html) and [W18](w18_review/review.html) forms remain unchanged. See the [W19 coordinator guide](w19_feedback.md). The [expert reading copy](questions/reading.html) shows answers and references for subsequent discussion. [Verifier test claims](questions/controls/README.md) are separate because some contain intentional errors.",
        "Two local measures answer different questions. Target coverage checks whether both readers found the requested information. Citation support checks whether the excerpts attached to one sentence support its entire claim. These exploratory results have no official competition standing.",
        "**NIH SPARK · PubMed/PMC Task 2** &nbsp; | &nbsp; [Challenge notes](rules.md) · [Research plan](SPARK_v02.md) · [All experiments](results/)",
        "**Read here on GitHub** for paired results and cases. For the interactive workflow, prompt inspector and run explorer, open [dashboard/index.html](dashboard/index.html), choose **Download raw file**, then open the saved file in a browser. No server or installation is required.",
        *recent(),
        "## Earlier paired experiments · W9–W11",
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
        "## W11 · Historical study",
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
        "The [expert review hub](calibration/README.md) separates candidate verification, citation support, target coverage and study scope. Send only the blind review form to reviewers. Do not post completed reviews in this repository.",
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
