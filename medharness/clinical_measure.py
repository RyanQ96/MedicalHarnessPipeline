"""Literal source reading pointers for the optional plain Writer first draft."""
import re

from . import _writer_contract as p


_NOTE = """

measure_checks marks words to reread in each S excerpt, never assignments to cards,
arms or values. For results you use, reread that attached source in full. Check its
parallel clauses to see exactly which arms share a measure. State what was counted
(events or people), the statistic and time basis only where explicit. Keep each
interval with its point estimate. Never convert measures or transfer a label from
the question, another clause, outcome or study."""

# Find words in the original excerpt, without interpreting the surrounding numbers.
_MARK = re.compile(
    r"\b(?:(?:mean|median)(?: number of)?|crude count|(?:total )?(?:number|count) of|"
    r"total events?|cumulative (?:risk|incidence)|hazard ratio|(?-i:HR)|"
    r"per (?:\d+(?:,\d{3})* )?(?:person|patient)[ -](?:years?|months?|days?)|"
    r"(?P<event>first|recurrent|any|at least (?:one|1)|one or more)\b"
    r"(?: (?!and\b|or\b)[a-z][a-z-]{1,23})?|"
    r"(?P<interval>(?:\d+(?:\.\d+)? *% *)?(?:CI|confidence interval)|IQR))\b", re.I,
)
_NON_EVENT = re.compile(
    r" (?:arms?|groups?|visits?|weeks?|days?|months?|years?|time|doses?|study|treatment|"
    r"participants?|patients?|line|phase|period|stage)\b", re.I,
)
_METHOD = re.compile(r"\b(?:methods?|design|background|protocol|introduction|title)\b", re.I)
_PLANNED = re.compile(
    r"\b(?:baseline|defined|planned|expected|sample size|would|will|could|should|may|"
    r"hypothesized|target|assumed)\b", re.I,
)
# Only for screening interval-only text. Never edit the source or locate a value.
_VALUE = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?: *%)?"
_INTERVAL = re.compile(
    rf" *[\[(] *(?:\d+(?:\.\d+)? *% *)?(?:CI|confidence interval|IQR) *[:,=]? *"
    rf"{_VALUE} *(?:to|,|–|—|-) *{_VALUE} *[\])]", re.I,
)


def _phrases(source):
    text, section = source["text"], source["section"]
    if (source["view"] not in ("abstract", "fulltext") or not isinstance(section, str)
            or _METHOD.search(section) or _METHOD.search(text) or _PLANNED.search(text)):
        return []
    if not re.search(r"\d", _MARK.sub("", _INTERVAL.sub("", text))):
        return []
    phrases = []
    for match in _MARK.finditer(text):
        if match["event"] and _NON_EVENT.match(text, match.end("event")):
            continue
        if not match["interval"] or phrases:
            phrases.append(match.group())
        if len(phrases) == 6:
            break
    return phrases


def request(payload, *, enabled):
    """Index only existing S addresses. Neither the lead nor the question selects cues."""
    schema = p.schema(payload, "B")
    plain = p.WRITE, payload, schema
    if not enabled:
        return plain
    ids = dict.fromkeys(s for card in payload["cards"] for s in card["source_ids"])
    checks = {}
    result = plain
    limit = min(32768 - p.CAP["write"], len(p.wire("write", *plain)) + 1024)
    for sid in ids:
        phrases = _phrases(payload["sources"][sid])
        if not phrases:
            continue
        proposed = {**checks, sid: phrases}
        candidate = p.WRITE + _NOTE, dict(payload, measure_checks=proposed), schema
        if len(p.wire("write", *candidate)) > limit:
            break
        result, checks = candidate, proposed
        if len(checks) == 8:
            break
    return result


def reconstruct(state, *, enabled):
    """Exact first write bytes for the paired plain arms, or None for no cards."""
    from .full_writer import project
    p.require(type(enabled) is bool, "expected a boolean treatment switch")
    payload, _, _ = project(state)
    if payload["cards"]:
        return p.wire("write", *request(payload, enabled=enabled))
