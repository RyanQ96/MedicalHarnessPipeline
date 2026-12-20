"""Opt-in P6.V. A one-slot contradiction check over an existing P5 direct row."""
from copy import deepcopy
from fractions import Fraction
import re


# Deliberately not a general quantity extractor. A second numeric occurrence,
# unknown unit, implicit comparator or extra clause makes the proof inapplicable.
_NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?|\.[0-9]+")
_SYMBOL = {"≥": ">=", "≤": "<=", ">=": ">=", "<=": "<=", ">": ">", "<": "<", "=": "="}
_WORDS = {
    ">=": ("at least", "no less than", "greater than or equal to"),
    "<=": ("at most", "no more than", "less than or equal to"),
    ">": ("greater than", "more than", "above", "older than"),
    "<": ("less than", "below", "younger than"), "=": ("exactly",),
}
_PREFIX = {**_SYMBOL, **{word: op for op, words in _WORDS.items() for word in words}}
_SUFFIX = {"or " + w: op for op, words in ((">=", ("more", "greater", "higher", "above", "older")),
                                         ("<=", ("less", "lower", "below", "younger"))) for w in words}
_REVERSE = {">": "<", "<": ">", ">=": "<=", "<=": ">=", "=": "="}
# A role word somewhere in a sentence is not sufficient (e.g. an outcome
# measured in eligible subjects). Require a label or a defining predicate.
_CUT = re.compile(r"^(?:cut-?off|threshold|criterion|criteria)\b|^(?:eligibility|inclusion):|"
                  r"\b(?:cut-?off|threshold|criterion|criteria):?$|"
                  r"\b(?:eligible (?:if|when)|(?:eligibility|entry|inclusion) require[sd]|restricted to|limited to)\b", re.I)
_UNSAFE = re.compile(r"\b(?:not|no|never|except|either|or|and|about|approximately|around|roughly|"
                     r"between|estimated|CI|confidence|calendar|year|published|publication)\b", re.I)
_UNITS = {}
for _base, _scale, _aliases in (
    ("scalar", 1, ("",)), ("percent", 1, ("%", "percent", "per cent")),
    ("pp", 1, ("pp", "percentage point", "percentage points")),
    ("h", 1, ("h", "hr", "hrs", "hour", "hours")), ("h", 24, ("d", "day", "days")),
    ("h", 168, ("week", "weeks")), ("year", 1, ("year", "years", "yr", "yrs")),
    ("mcg", 1, ("μg", "ug", "mcg")), ("mcg", 1000, ("mg",)), ("mcg", 10**6, ("g",)),
    ("ml", 1, ("ml",)), ("ml", 1000, ("l",)),
):
    for _alias in _aliases:
        _UNITS[_alias] = (_base, _scale)


def _take(text, forms):
    """Consume a complete comparison token at the end, longest first."""
    for token in sorted(forms, key=len, reverse=True):
        if text.casefold().endswith(token):
            rest = text[:-len(token)]
            if token in _SYMBOL or not rest or rest.endswith(" "):
                return rest.strip(), forms[token]
    return text, None


def _slot(line, match):
    # Parse only flat 'field op value unit', 'field value unit or higher', or
    # 'label: value unit op field'. Retain the full nonnumeric field as identity.
    left = " ".join(line[:match.start()].split())
    right = " ".join(line[match.end():].split()).removesuffix(".")
    field, op = _take(left, _PREFIX)
    unit = right
    if op is None:
        unit, op = _take(right, _SUFFIX)
    if op is None:
        rev = re.fullmatch(r"([^<>=≤≥]*)(>=|<=|[<>=≤≥])\s*([A-Za-z][A-Za-z -]*)", right)
        if not rev or (left and not left.endswith(":")):
            return None
        unit, op = rev[1].strip(), _REVERSE[_SYMBOL[rev[2]]]
        field = (left + " " + rev[3]).strip()
    # SI prefixes are case-sensitive (Mg is not mg). Do not fold away that distinction.
    key = unit.replace("µ", "μ")
    if key in ("mL", "L"):
        key = key.lower()
    if (not re.fullmatch(r"[A-Za-z]+(?:[ :\-]+[A-Za-z]+)*:?", field) or _UNSAFE.search(field)
            or key not in _UNITS or len(match[0]) > 32):
        return None
    base, scale = _UNITS[key]
    return dict(text=line, span=list(match.span()), field=field, op=op, unit=unit,
                base=base, value=str(Fraction(match[0]) * scale))


def _compare(a, b):
    if a["field"] != b["field"]:
        return "different_frame"
    if a["base"] != b["base"]:
        return "incomparable_units"
    x, y = Fraction(a["value"]), Fraction(b["value"])
    p, q = a["op"], b["op"]
    if x == y and p == q:
        return "equivalent"
    if p == q == "=":
        return "different_value"
    if "=" in (p, q):
        return "mixed_predicates"
    cut = _CUT.search(a["field"])
    if p[0] == q[0]:
        # A tighter observation can imply a weaker one. Only an explicitly
        # specified boundary promises an exact inclusion rule at that endpoint.
        if cut and x == y:
            return "strictness"
        if cut and p == q:
            return "different_value"
        return "overlapping_bounds"
    lo, hi = (x, y) if p[0] == ">" else (y, x)
    if lo > hi or (lo == hi and (cut or len(p) == 1 or len(q) == 1)):
        return "opposite_bounds"
    return "overlapping_bounds"


_VETO = {"strictness", "opposite_bounds", "different_value"}


def apply(item, direct_decision):
    """Return a distinct V1 row. V0, its usage, and the original witness are never edited."""
    row = deepcopy(direct_decision)
    row.update(direct_reason=row.get("reason"), veto=False, witness=None, action="unchanged",
               reason="not_direct_support")
    if (row.get("mode") != "direct" or row.get("status") != "supported" or row.get("accepted") is not True
            or row.get("called") is not True or row.get("error") or row.get("direct_reason") != ""
            or (row.get("usage") or {}).get("finish") != "stop" or row.get("id") != item.get("id")):
        return row
    row.update(action="abstain", reason="invalid_coordinates")
    lines = {f"{p}{i}": text for p, group in (("R", "result"), ("C", "context"))
             for i, text in enumerate(item[group], 1)}
    refs = row["refs"]
    if "Y" in refs:
        row["reason"] = "publication_scope"
        return row
    if not set(refs) <= lines.keys() or not any(r.startswith("R") for r in refs):
        return row
    claim = list(_NUMBER.finditer(item["claim"]))
    evidence = [(ref, m) for ref, line in lines.items() for m in _NUMBER.finditer(line)]
    if len(claim) != 1 or len(evidence) != 1:
        row["reason"] = "nonunique_slot" if len(claim) > 1 or len(evidence) > 1 else "missing_slot"
        return row
    ref, number = evidence[0]
    if ref not in refs:
        row["reason"] = "uncited_slot"
        return row
    if any(re.fullmatch(r"(?:18|19|20)\d\d", m[0]) for m in (claim[0], number)):
        row["reason"] = "possible_year"
        return row
    a, b = _slot(item["claim"], claim[0]), _slot(lines[ref], number)
    if not a or not b:
        row["reason"] = "unsupported_form"
        return row
    reason = _compare(a, b)
    row.update(reason=reason, witness=dict(ref=ref, claim=a, source=b))
    if reason in _VETO:
        row.update(action="veto", veto=True, status="unsupported", accepted=False)
    return row
