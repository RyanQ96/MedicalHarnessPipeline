"""Check explicitly labeled confidence intervals against the sentence's own citations."""
import re
from decimal import Decimal

_NUM = r"(?:[+−-]\s*)?(?:\d+(?:\.\d+)?|\.\d+)(?:\s*%)?"
_CI = re.compile(
    r"\b(?P<level>\d+(?:\.\d+)?)\s*%\s*(?:CI\b|confidence interval(?:\s*(?:\(CI\)|\[CI\]))?)"
    rf"\s*(?:[:=,]|of)?\s*[\[(]?\s*(?P<lo>{_NUM})\s*(?:to|,|–|—|-)\s*(?P<hi>{_NUM})(?![\d.]*\d)",
    re.I,
)


_SUFFIX = re.compile(
    rf"(?<![\d.])(?P<lo>{_NUM})\s*(?:to|,|–|—|-)\s*(?P<hi>{_NUM})\s*,\s*"
    r"(?P<level>\d+(?:\.\d+)?)\s*%\s*CI\b", re.I,
)


# Source shorthand, e.g. "MD (95% CI): -4.4 (-5.3, -3.5)".
# Require one estimate followed immediately by a pair, never another endpoint.
_ESTIMATE = re.compile(
    rf"\(\s*(?P<level>\d+(?:\.\d+)?)\s*%\s*CI\s*\)\s*(?:of|:|=)?\s*{_NUM}"
    rf"\s*(?:ml|mg|points?)?\s*\(\s*(?P<lo>{_NUM})\s*(?:to|,|–|—|-)\s*(?P<hi>{_NUM})\s*\)",
    re.I,
)


def _value(raw):
    return Decimal("".join(raw.split()).rstrip("%").replace("−", "-"))


def _key(m):
    return (_value(m["level"]), _value(m["lo"]), _value(m["hi"]), "%" in m["lo"] + m["hi"])


def check(text, excerpts, *, omit_unverified=False):
    """Return text with unambiguous reversals repaired, plus all flags for review.

    Only swap the two literal endpoints if that exact ordered pair, level and scale
    occur together in one cited span. Never infer a new endpoint or move a decimal.
    Matching limits alone cannot establish the study, outcome or effect measure.
    """
    sources = {_key(m) for source in excerpts for fmt in (_CI, _SUFFIX, _ESTIMATE) for m in fmt.finditer(source)}
    issues = []

    def inspect(m):
        level, lo, hi, percent = key = _key(m)
        if lo <= hi and key in sources:
            return m.group()
        repair = lo > hi and (level, hi, lo, percent) in sources and key not in sources
        issues.append(dict(interval=m.group(), problem="descending" if lo > hi else "unmatched", repaired=repair))
        if repair:
            return (text[m.start():m.start("lo")] + m["hi"].strip() +
                    text[m.end("lo"):m.start("hi")] + m["lo"].strip())
        return m.group()

    checked = _CI.sub(inspect, text)
    if omit_unverified:
        for issue in issues:
            if not issue["repaired"]:
                # Remove only a self-contained parenthetical after an estimate.
                # Embedded intervals need review to avoid destroying an adjacent claim.
                pattern = r"(?<=[0-9%])\s*\(\s*" + re.escape(issue["interval"]) + r"\s*\)"
                checked, count = re.subn(pattern, "", checked, count=1)
                if not count:
                    # Preserve the effect in a complete parenthesis like (RR 0.93; 95% CI ...).
                    prefix = rf"(\(\s*(?:RR|OR|HR|MD|SMD|hazard ratio|risk ratio|odds ratio)\s*[,=:]?\s*{_NUM})"
                    suffix = r"\s*;\s*" + re.escape(issue["interval"]) + r"\s*\)"
                    checked, count = re.subn(prefix + suffix, r"\1)", checked, count=1, flags=re.I)
                issue["omitted"] = bool(count)
    return checked, issues
