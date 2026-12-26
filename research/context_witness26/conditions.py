"""Locate one literal enrollment bound. Equal quantities cannot identify a field."""
import re

from medharness import _writer_contract as protocol
from medharness import claims, grounding, scope_appeal, study_context

from .provenance import only, require


# Operate on the original string so offsets always address the displayed quote.
_PREFIX = {
    "<=": r"<=|≤|at most|no more than|less than or equal to",
    ">=": r">=|≥|at least|no less than|greater than or equal to",
    "<": r"<|below|under|less than|younger than",
    ">": r">|above|over|more than|greater than|older than",
}
_OPS = tuple(_PREFIX)
_OPERATOR = re.compile(r"(?<![<>=≤≥])(?:" + "|".join(
    r"((?:\b|(?=[<≥>≤]))(?:" + _PREFIX[op] + r"))" for op in _OPS
) + r")\s*$", re.I)
_SUFFIX = {
    "<=": r"or (?:less|lower|below|younger|fewer)",
    ">=": r"or (?:more|higher|above|older|greater)",
}
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?!\d|\.\d)")
_POPULATION = re.compile(
    r"\b(?:patients?|people|persons?|participants?|adults?|subjects?|children|individuals?|"
    r"aged?|men|women|eligible|eligibility|enrol\w*|included|inclusion|recruited|volunteers?)\b", re.I)
_ENROLL = re.compile(
    r"\b(?:eligib\w*|inclusion|enrol\w*|recruited|randomi[sz]ed|randomly assigned|"
    r"we included|were included|assigned at random)\b", re.I)
_OTHER = re.compile(
    r"\b(?:CI|confidence|interval|changes?|reduction|increase|decrease|response|responders?|"
    r"effect|endpoint|outcome|difference|risk|hazard|odds|events?|incidence|dose|dosage|"
    r"received|receiving|reduced|improved|achieved|follow.up|decline|mortality|"
    r"exclusion|excluded|excluding|without|not|never|versus|vs)\b|\bp\s*[<=>]", re.I)
_METHOD_VETO = re.compile(
    r"\b(?:CI|confidence interval|results?|conclusions?|significant\w*|hazard ratio|"
    r"risk ratio|odds ratio|exclu\w*|ineligible|subgroup|post.hoc|unless|except|"
    r"not|never|analys[ie]s|analy[sz]ed|follow.up)\b|\bp\s*[<=>]", re.I)


def missing(item, sources):
    support = " ".join(str(sources[s][k] or "") for s in item["source_ids"]
                       for k in ("title", "year", "text"))
    return only(protocol.numbers(item["text"]) - protocol.numbers(support), "missing value count")


def _measurement(text, number):
    left = text[:number.start()]
    # Reuse the native quantity vocabulary. Unsupported and compound units abstain.
    quantity = grounding._QUANTITY.match(text, number.start())
    require(quantity and quantity["value"] == number[0], "quantity")
    unit = (quantity["unit"] or "").lower().rstrip("s")
    require(unit in {"%", "year", "month", "mmhg", "bpm", "kg", "cm", "m", "mmol/l", "mol/l", "mg/dl", "mg/l"},
            "unit")
    rest = text[quantity.end():]
    require(not re.match(r"\s*(?:[/‰%]|\b(?:CI|confidence|change|reduction|increase|"
                         r"decrease|response|improvement|dose|difference|decline|"
                         r"of (?:all|the|patients|participants|subjects|adults))\b)", rest, re.I),
            "not an enrollment measurement")
    hits = []
    # Parse the full phrase (e.g. "no more than" contains "more than").
    m = _OPERATOR.search(left)
    if m:
        hits.append((_OPS[m.lastindex - 1], m.start(), quantity.end()))
    for op, pattern in _SUFFIX.items():
        m = re.match(r"(?: of age)?\s+(?:" + pattern + r")\b", rest, re.I)
        if m:
            hits.append((op, number.start(), quantity.end() + m.end()))
    op, start, end = only(hits, "operator count")
    require(not re.search(r"(?:[<>≤≥=+−-]|\b(?:not|no))\s*$", text[:start], re.I),
            "ambiguous operator")
    return dict(start=start, end=end, text=text[start:end], operator=op, unit=unit)


def _bound(text, value):
    number = only([m for m in _NUMBER.finditer(text) if protocol.numbers(m[0]) == {value}],
                  "numeric occurrence count")
    bound = _measurement(text, number)
    require(not re.match(r"\s*(?:[-–—−]|to\b|through\b|and\b|or\b)\s*[<>≤≥=]*\s*\d",
                         text[bound["end"]:], re.I), "compound bound")
    before = text[:bound["start"]].rsplit(";", 1)[-1]
    markers = list(_POPULATION.finditer(before))
    require(markers and not _OTHER.search(before[markers[-1].start():]), "population context")
    return bound


def possible_observation(sp):
    text = sp["text"]
    if (scope_appeal._METHOD.match(text) or scope_appeal._REGISTRATION.match(text)
            or re.match(r"^(?:background|objective|eligibility|inclusion)\b", text, re.I)):
        return False
    return bool(claims._RESULT.search(text) or re.match(r"^results?:", text, re.I)
                or (not _ENROLL.search(text) and protocol.numbers(text)))


def competing_bound(lines, method, bound):
    """Veto competing eligibility or exclusion bounds, even outside the selected path."""
    for sp in lines:
        text = sp["text"]
        if sp["view"] != "abstract" or not (_POPULATION.search(text) or _ENROLL.search(text)
                                             or re.search(r"\bexclu\w*|\bineligible", text, re.I)):
            continue
        for number in _NUMBER.finditer(text):
            try:
                other = _measurement(text, number)
            except ValueError:
                continue
            if other["unit"] == bound["unit"] and (sp["id"] != method or other != bound):
                return True
    return False


def claim_bound(item, sources):
    value = missing(item, sources)
    bound = _bound(item["text"], value)
    return value, bound


def method_bound(sp, value, claim):
    text = sp["text"]
    require(sp["view"] == "abstract" and not _METHOD_VETO.search(text)
            and not re.match(r"^(?:background|objectives?|discussion)\s*:", text, re.I)
            and (study_context._method(sp) or _ENROLL.search(text)), "method")
    bound = _bound(text, value)
    require((bound["operator"], bound["unit"]) == (claim["operator"], claim["unit"]),
            "different quantity")
    return bound
