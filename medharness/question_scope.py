"""Resolve explicit report-date constraints separately from eligibility and follow-up."""
from dataclasses import dataclass
import re

_Y = r"(?:19|20)\d{2}"
_LIST = rf"\b{_Y}\b(?:\s*(?:,|/|and\b|or\b)\s*(?:and\s+)?\b{_Y}\b)*"
_DOC = r"(?:reports?|papers?|publications?|trials?|studies|study|analyses|analysis)\b"
_OPEN = r"(?:since|from|after|before|through|until|starting in|on or after|at least|no earlier than)"
_BOUND = re.compile(rf"\b(?P<op>{_OPEN})\s+(?P<year>{_Y})\b", re.I)
_EXACT = re.compile(
    rf"\b(?:published|reported|appeared|publications?|papers?|reports?)\s+(?:(?:in|of|from)\s+)?({_LIST})"
    rf"|({_LIST})\s+(?:(?:original|screening|clinical|primary|randomi[zs]ed|cohort|controlled|"
    rf"multicenter|pivotal|observational|trial|main|outcome|safety|phase [\dIVX]+)\s+){{0,3}}{_DOC}", re.I)
_PERIOD = re.compile(rf"\b(?:(?:between|from)\s+)?({_Y})\s*(?:-|–|to|through|and)\s*({_Y})\b", re.I)
_CLINICAL = re.compile(r"\b(?:enroll\w*|recruit\w*|diagnos\w*|randomized in|followed|"
                       r"follow.up|treated|born|events?|patients?|accrual)\b[^.,;?]{0,30}$", re.I)
_REPORT = re.compile(rf"\b(?:published|reported|appeared|{_DOC})(?:\s+in)?\s*$", re.I)


@dataclass(frozen=True)
class Years:
    allowed: tuple = ()
    start: int = 0
    end: int = 9999

    def accepts(self, doc):
        if not self.allowed and self.start == 0 and self.end == 9999:
            return True
        value = str(doc.get("year", ""))
        if not re.fullmatch(_Y, value):
            return False
        y = int(value)
        return self.start <= y <= self.end and (not self.allowed or y in self.allowed)


def years(question):
    """Only impose global bounds on unambiguous publication requests.

    Mixed instructions are left to the per-subquestion pass. A year attached to
    enrollment, follow-up, a disease name or a sample count is not a report date.
    """
    ranges, masked = [], list(question)
    for pattern in (_PERIOD, _BOUND):
        for m in pattern.finditer("".join(masked)):
            before = question[:m.start()]
            if pattern == _PERIOD and "and" in m[0].lower() and not m[0].lower().startswith("between"):
                continue
            if not _REPORT.search(before):
                continue
            if pattern == _PERIOD:
                ranges.append(tuple(map(int, m.groups())))
            else:
                op, y = m["op"].lower(), int(m["year"])
                if op in ("until", "before", "through"):
                    ranges.append((0, y - (op == "before")))
                else:
                    ranges.append((y + (op == "after"), 9999))
            masked[m.start():m.end()] = " " * len(m.group())
    dates = set()
    for m in _EXACT.finditer("".join(masked)):
        if m[2] and (_CLINICAL.search(question[:m.start()]) or
                     re.search(rf"\b{_OPEN}\s*$", question[:m.start()], re.I)):
            continue
        dates.update(map(int, re.findall(_Y, m[1] or m[2])))
    if ranges:
        if dates or len(ranges) > 1 or ranges[0][0] > ranges[0][1]:
            return Years()
        return Years((), *ranges[0])
    # An exact match on a single subquestion cannot restrict a second paper
    # with a date outside the parser's grammar. Defer partial matches to the
    # per-facet reviewer, which sees every report's year.
    mentioned = {int(y) for y in re.findall(r"\b" + _Y + r"\b", question)}
    if dates and mentioned - dates:
        return Years()
    return Years(tuple(sorted(dates)))
