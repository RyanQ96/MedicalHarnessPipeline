"""Narrow report and effect-type checks. No clinical entailment or automatic closure."""

import re
from decimal import Decimal

from ._writer_contract import require
from .reader import _exact_offset
from .requirement_check import FIELDS

# Explicit report labels only. A visit, an endpoint, or a publication year is not a phase.
_STAGE = re.compile(
    r"\b(?P<original>original (?:trial |study )?(?:report|publication)s?)\b"
    r"|\b(?P<follow_up>(?:extended|long[- ]term) follow[- ]up)\b",
    re.I,
)
_MEASURE = re.compile(
    r"\b(?:(?P<hr>(?-i:HRs?)|hazard ratios?)|(?P<acceleration>(?:time )?acceleration factors?)"
    r"|(?P<rr>(?-i:RRs?)|risk ratios?)|(?P<odds>odds ratios?))\b",
    re.I,
)
_POINT = re.compile(r"\s*(?:(?:was|of|is)\s+|[,=:]\s*)?(\d+(?:\.\d+)?|\.\d+)(?!\w|\.\d|\s*%)", re.I)
_DESIGN = re.compile(r"^\s*(?:methods?|objectives?|design|background)\s*(?::|$)", re.I)


def _hits(pattern, text):
    return [dict(kind=m.lastgroup, start=m.start(), end=m.end()) for m in pattern.finditer(text)]


def stages(text):
    return _hits(_STAGE, text)


def measures(text):
    hits = _hits(_MEASURE, text)
    for hit in hits:
        value = _POINT.match(text, hit["end"])
        if value:
            hit.update(value=value[1], end=value.end())
    return hits


def observations(spans, result):
    records = []
    for sid in result:
        sp = spans[sid]
        if _DESIGN.match(sp["section"]) or _DESIGN.match(sp["text"]):
            continue
        records.extend(dict(m, source=sid) for m in measures(sp["text"]))
    return records


def requirements(question, requests):
    """Accept only the slot lists returned by requirement_check.plan, never call it."""
    out = []
    for i, slots in enumerate(requests or [], 1):
        fields = {}
        for slot in slots:
            name, phrase = slot["field"], slot["phrase"]
            require(
                name in FIELDS and isinstance(phrase, str) and phrase.strip(), "invalid question slot"
            )
            start = _exact_offset(phrase, question)
            require(start is not None, "ambiguous or unanchored question slot")
            fields.setdefault(name, []).append(dict(text=phrase, start=start, end=start + len(phrase)))
        require(fields, "empty question side")
        out.append(dict(id=f"R{i}", fields=fields))
    return out


def _one(hits):
    return hits[0]["kind"] if len(hits) == 1 else None


def _check_measure(expected, observed, claim):
    if not expected or len(observed) != 1 or "value" not in observed[0]:
        return "unknown"
    result = observed[0]
    if result["kind"] != expected:
        return "incompatible"
    asserted = measures(claim)
    if len(asserted) != 1 or "value" not in asserted[0]:
        return "unknown"
    if asserted[0]["kind"] != expected or Decimal(asserted[0]["value"]) != Decimal(result["value"]):
        return "incompatible"
    return "aligned"


def compare(request, row, claim, spans, *, subjects=()):
    """Compare one requested side with one already checked row, never all cited lines pooled."""
    fields = request["fields"]
    status = dict.fromkeys(fields, "unknown")
    single = {k: v[0]["text"] for k, v in fields.items() if len(v) == 1}
    if len(row["result"]) == 1:
        sp = spans[row["result"][0]]
        text = sp["text"]
        design = _DESIGN.match(sp["section"]) or _DESIGN.match(text)
        if not design:
            # Local identity requires a literal on the result itself. Merely being
            # in the same report or having a shared registration is insufficient.
            for key in ("study", "endpoint"):
                if key in single and all(
                    _exact_offset(single[key], s) is not None for s in (text, claim)
                ):
                    status[key] = "aligned"
            if (
                any(
                    name != single.get("study") and _exact_offset(name, text, unique=False) is not None
                    for name in subjects
                )
                and "study" in fields
            ):
                status["study"] = "unknown"
            if "publication" in single:
                wanted = _one(stages(single["publication"]))
                seen = _one(row["stage_hints"])
                if wanted and seen:
                    status["publication"] = "aligned" if wanted == seen else "incompatible"
                    # A retrospective reference inside a later paper is not a primary result.
                    labels = stages(text) + stages(claim)
                    if wanted == seen and any(x["kind"] != seen for x in labels):
                        status["publication"] = "unknown"
            if "statistic" in single:
                label = _MEASURE.fullmatch(single["statistic"])
                expected = label.lastgroup if label else None
                status["statistic"] = _check_measure(expected, row["observations"], claim)
    overall = "unknown"
    if "incompatible" in status.values():
        overall = "incompatible"
    elif "study" in fields and "statistic" in fields and all(v == "aligned" for v in status.values()):
        overall = "aligned"
    return dict(request=request["id"], fields=status, status=overall)
