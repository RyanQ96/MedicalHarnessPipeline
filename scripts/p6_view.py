"""Offline P6 question inspection from decoded votes, metrics and completed replay."""
from html import escape
import re

from scripts.p5_blind import require
from scripts.p5m_packets import _project
from scripts.p6_readers import _extract
from scripts.p6_stats import _rendered


_TITLES = {
    "R": "Selected findings",
    "R_post": "Selected findings after verification",
    "A": "Direct synthesis",
    "A_post": "Direct synthesis after verification",
    "B": "Planned synthesis",
    "B_post": "Planned synthesis after verification",
    "C_raw": "Proposed revision or unchanged verified B",
    "C_delivered": "Delivered answer after revision checks",
}

_STATES = {
    "empty_B": "B produced no answer.",
    "empty_B_post": "No B sentences passed verification.",
    "review_failed": "The review failed.",
    "keep": "The review recommended keeping the answer.",
    "invalid_nomination": "The proposed change failed the nomination checks.",
    "patch_failed": "The revision step returned no sentence.",
    "patch_invalid": "The replacement sentence failed validation.",
    "required_link_missing": "The revision omitted a required citation.",
    "unchanged": "The proposed revision matched the existing answer.",
    "patch_removed": "Verification removed the revised sentence.",
    "export_unchanged": "The revision did not change the export.",
    "recheck_failed": "The revision failed the final check.",
    "recheck_invalid": "The final check returned an invalid decision.",
    "delivered": "The revised answer passed the final check.",
}


def _why(value):
    # Readers sometimes mention masked labels in prose. Excerpt numbers follow
    # the packet's first-use order, which is also the order in this display.
    text = re.sub(r"\b[0-9a-fA-F]{24}\b", "masked answer", value)
    return escape(re.sub(r"\bR([1-9]\d*)\b", r"excerpt \1", text))


def _correction(c):
    status = _STATES[c["state"]]
    if c["fallback"]:
        status += " The system discarded the attempted revision and restored B_post."
    elif c["state"] != "delivered":
        status += " The system retained B_post."
    return f"<p><strong>Revision outcome</strong> {status}</p>"


def _targets(prefix, readers, score):
    rows = ['<table><caption>Reference targets and sufficient sentence groups</caption>'
            '<thead><tr><th scope="col">Target</th><th scope="col">Reader 1</th>'
            '<th scope="col">Reader 2</th></tr></thead><tbody>']
    for n, pair in enumerate(zip(*readers, strict=True), 1):
        key = f"t{n}"
        state = ("Grounded" if key in score["grounded"] else
                 "Credited without full support" if key in score["credited"] else
                 "Abstention" if key in score["unresolved"] else
                 "Split" if key in score["split"] else "No credit")
        rows.append(f'<tr id="{prefix}-t{n}"><th scope="row">Target {n}<br>{state}</th>')
        for vote in pair:
            require(vote["target_id"] == key, "Target order mismatch")
            groups = vote["groups"]
            summary = "Abstained" if groups is None else "No sufficient group"
            if groups:
                summary = " or ".join(" + ".join(
                    f'<a href="#{prefix}-s{j}">S{j}</a>' for j in group) for group in groups)
            rows.append(f'<td>{summary}<p>{_why(vote["why"])}</p></td>')
        rows.append("</tr>")
    return "".join(rows) + "</tbody></table>"


def _sentences(prefix, answer, votes):
    if not answer["sentences"]:
        return "<p>No answer sentences.</p>"
    blocks, excerpts = [], {}
    for n, sentence in enumerate(answer["sentences"], 1):
        blocks.append(f'<section id="{prefix}-s{n}"><h5>Sentence S{n}</h5>'
                      f'<p>{escape(sentence["text"])}</p>')
        for reader, (first, second) in enumerate(zip(votes["first"], votes["second"], strict=True), 1):
            vote = first["sentences"][n - 1]
            flags = [label for field, label in (("misbound", "misattribution"),
                     ("overreach", "overreach")) if vote[field]]
            flags_text = ", ".join(flags) or "no flags"
            targets = [f'<a href="#{prefix}-t{k}">Target {k}</a>' for k, target in enumerate(second, 1)
                       if any(n in group for group in target["groups"] or [])]
            coverage = ", ".join(targets) or "No sufficient group uses this sentence"
            blocks.append(f'<p><strong>Reader {reader}</strong> · {escape(vote["support"])} support'
                          f' · {flags_text} · {coverage}<br>{_why(vote["why"])}</p>')
        blocks.append("<details><summary>Cited evidence in sentence order</summary><ol>")
        for sid in sentence["source_ids"]:
            source = answer["sources"][sid]
            num = excerpts.setdefault(sid, len(excerpts) + 1)
            identity = " · ".join(escape(str(source[k])) for k in
                                  ("record_id", "year", "title", "section") if source.get(k))
            blocks.append(f'<li><strong>Excerpt {num}</strong> · {identity}'
                          f'<blockquote>{escape(source["text"])}</blockquote></li>')
        blocks.append("</ol></details></section>")
    return "".join(blocks)


def _admission(result):
    parts = ["<details><summary>Technical verification and deletions</summary>",
             "<p>Sentence numbers here refer to each version before verification. "
             "Reader judgments are separate. A rejected revision can revert to B_post.</p>"]
    for name in "RABC":
        if name not in result["arms"]:
            parts.append("<p>C had no separate revision to verify.</p>")
            continue
        arm = result["arms"][name]
        status = arm.get("failure") or arm["status"]
        parts.append(f'<h4>{name} · {escape(status.replace("_", " "))}</h4>')
        if not arm["raw"]:
            parts.append("<p>No valid input sentences.</p>")
            continue
        parts.append("<ul>")
        for n, flags in enumerate(arm["flags"], 1):
            if n in arm["final_indices"]:
                outcome = f'Kept as S{arm["final_indices"].index(n) + 1} after verification'
            elif flags:
                outcome = "Removed by structural checks · " + ", ".join(
                    escape(f.replace("_", " ")) for f in flags)
            elif n not in arm["kept"]:
                outcome = "Removed at local check" if status != "local_unresolved" else "Local check unresolved"
            else:
                outcome = ("Removed at whole-answer check" if status == "global_checked"
                           else "Whole-answer check unresolved")
            parts.append(f"<li>S{n} · {outcome}</li>")
        parts.append("</ul>")
    return "".join(parts) + "</details>"


def case_html(index, record, votes, scores):
    """Render one completed question without reading files or exposing private mappings."""
    require(type(index) is int and 1 <= index <= 6, "Invalid question index")
    result = record["result"]
    case = _extract(record["input"], result)
    exports = _rendered(result)
    parts = [f'<h3>Question {index}</h3><p>{escape(case["question"])}</p>',
             _correction(result["correction"]),
             "<p>Open two versions to compare them. Sentence and excerpt numbers are local to each "
             "version. A plus sign joins sentences that a reader considered sufficient together.</p>"]
    for label, title in _TITLES.items():
        answer, vote, score = case["arms"][label], votes[label], scores[label]
        require(vote["visible"] == _project(answer)[0], "Ballot does not match this answer")
        require(len(vote["first"]) == len(vote["second"]) == 2 and
                all(len(reader["sentences"]) == len(answer["sentences"]) for reader in vote["first"]),
                "Incomplete sentence ballots")
        count = len(answer["sentences"])
        require(all(len(reader) == 4 and all(
            type(n) is int and 1 <= n <= count
            for target in reader for group in target["groups"] or [] for n in group)
            for reader in vote["second"]), "Invalid target links")
        prefix = f"p6-q{index}-{label}"
        support = f'{len(score["supported"])}/{count} fully supported' if count else "Empty answer"
        parts.append(f'<details><summary>{label} · {title} · {len(score["grounded"])}/4 grounded'
                     f' · {support}</summary>')
        text = exports[label]["response_str"]
        parts.append("<h4>Exported response</h4>" + (f"<pre>{escape(text)}</pre>" if text else
                                                     "<p>Empty response.</p>"))
        parts.append("<h4>Sentence evidence and reader judgments</h4>")
        parts.append(_sentences(prefix, answer, vote))
        parts.append(_targets(prefix, vote["second"], score))
        parts.append("</details>")
    parts.append(_admission(result))
    return "\n".join(parts)
