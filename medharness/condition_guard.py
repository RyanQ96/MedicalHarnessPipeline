"""Numerical checks for a single finding with explicitly linked definition lines."""
import re
from decimal import Decimal

from . import grounding, report_reader


DEFINITION = re.compile(r"\b(?:defined|definition|threshold|criteria|criterion|constituted|"
                        r"responders? (?:were|had)|primary (?:end ?point|outcome)|"
                        r"(?:response|treatment success) (?:was|meant|required))\b", re.I)

# Neither notation for the trial phase can supply a measurement of three.
_PHASE_LABEL = re.compile(r"\bphase\s+([ivx]+[ab]?|\d+[ab]?)\b", re.I)
_PHASE = re.compile(r"\bphase\s+(III|3)\b(?![./-]\d|\s*%)", re.I)
# The existing version guard covers TRIAL-2 and TRIAL 002. Also bind TRIAL 2
# when the report explicitly uses the same numbered series.
_SERIES = re.compile(r"\b([A-Z][A-Z0-9]{2,}) (\d+)\b(?!\.\d)")
_BOUND = re.compile(r"(?<![\w<>=≥≤])(?:≥|>=|at least\s+(?:a\s+)?)\s*"
                    r"(\d+(?:\.\d+)?)\s*%(?![%\d])", re.I)
_CHANGE = r"(?:reduction|decrease|improvement|increase)"
_BEFORE = re.compile(rf"\b({_CHANGE})(?: in [\w -]{{1,48}})?(?: of| by)?\s+$", re.I)
_CONFLICT = re.compile(r"(?:[<>=≤≥]|\b(?:not|at most|at least|less than|more than)(?: a)?)\s*$", re.I)
_AFTER = re.compile(rf"\s+({_CHANGE})\b", re.I)
_METHOD = re.compile(r"^(?:methods?|design|study design|background|objective[s]?|participants?|"
                     r"interventions?|patients and methods)\s*:", re.I)


def _threshold(text, match):
    """Require a change threshold, never an ordinary rate or confidence level."""
    left, right = text[:match.start()], text[match.end():]
    if _CONFLICT.search(left) or re.match(r"\s*(?:of|CI|confidence interval)\b", right, re.I):
        return None
    change = _AFTER.match(right) or _BEFORE.search(left)
    if change and 0 < Decimal(match[1]) <= 100:
        return change[1].casefold(), Decimal(match[1])


def guard(text, results, context, definitions):
    """Allow only the specific definition-bound occurrences to skip the result rate check."""
    if not results or any(sp["view"] == "title" for sp in results):
        return ["missing_result"]
    spans = results + context + definitions
    if not results[0]["key"] or len({sp["key"] for sp in spans}) != 1:
        return ["cross_paper"]
    if any(sp["view"] == "title" or sp in results for sp in definitions):
        return ["invalid_definition"]
    evidence = [sp["text"] for sp in spans]
    phases = {p.lower() for line in evidence for p in _PHASE_LABEL.findall(_PHASE.sub("phase III", line))}
    if any(p.lower() not in phases for p in _PHASE_LABEL.findall(_PHASE.sub("phase III", text))):
        return ["unlinked_phase"]
    series = {pair for line in evidence for pair in _SERIES.findall(line)}
    for name, version in _SERIES.findall(text):
        if (name, version) not in series and any(n == name for n, _ in series):
            return ["unlinked_version"]

    linked = {_threshold(sp["text"], m) for sp in definitions if DEFINITION.search(sp["text"])
              for m in _BOUND.finditer(sp["text"])}

    def change(m):
        key = _threshold(text, m)
        if key and key in linked:
            return "threshold"
        return ">=" + m[1] + "%" if key else m.group()

    def prepare(sp):
        return dict(sp, text=_PHASE.sub("phase three", sp["text"]))

    # The original citations may also contain enrollment or randomization lines.
    observed, extra = [], [prepare(sp) for sp in context + definitions]
    for sp in results:
        target = extra if _METHOD.match(sp["text"].strip()) else observed
        if sp["text"].strip():
            target.append(prepare(sp))
    claim = _PHASE.sub("phase three", _BOUND.sub(change, text))
    flags = report_reader.guard(claim, observed, extra)
    if flags:
        return flags

    # Confidence limits and effect estimates need result evidence even when
    # identical numbers occur in a title or an explicitly linked method.
    clean = [report_reader._plain(sp["text"]) for sp in observed]
    numeric = _SERIES.sub(lambda m: m[1] if m.groups() in series else m.group(), claim)
    return grounding._mismatches(grounding._normalize(report_reader._plain(numeric), clean),
                                 [grounding._normalize(s) for s in clean])
