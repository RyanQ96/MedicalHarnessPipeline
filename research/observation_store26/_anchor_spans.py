"""Source-local addresses. Only numeric notation and literal boundaries are parsed."""

from dataclasses import dataclass
import re

from medharness._writer_contract import require
from .binding import _JOIN, _SPLIT, _VS, _locations


# Consume quantities before testing their role. A failed boundary must never expose
# a shorter suffix (e.g. 5 in −.5%, the exponent, or the upper limit of a CI).
_DEC = r"(?:\d+(?:[.·]\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
_NUM = rf"(?:[+−-][ \t]*)?{_DEC}(?:[ \t]*[%‰])?"
_CMP = r"(?:[<>]=?|[≤≥])"
_LEVEL = r"(?:\d+(?:\.\d+)?\s*(?:%|percent\b)\s*)?"
_CI = r"\b(?:CI\b|confidence interval\b(?:\s*(?:\(CI\)|\[CI\]))?)"
_LIMITS = rf"{_NUM}\s*(?:to|[,–—−-])\s*{_NUM}(?:\s+percent\b)?"
_COUNT = (r"(?:\bn\s*[=:]\s*\d+(?:,\d{3})*|\d+\s*(?:/|\bof\b)\s*\d+"
          r"|\(\s*\d+\s*\)|\d+(?=\s*\(\s*\d+(?:\.\d+)?\s*%\s*\)))")
_TOKEN = re.compile(
    rf"(?P<ci>{_LEVEL}{_CI}\s*[,=:]?\s*(?:\[\s*{_LIMITS}\s*\]|\(\s*{_LIMITS}\s*\)|{_LIMITS}))"
    rf"|(?P<p>\bp(?:[ -]value)?\s*(?:=|{_CMP})\s*{_DEC})"
    rf"|(?P<count>{_COUNT})"
    rf"|(?P<other>{_LEVEL}{_CI}\s*[,=:]?\s*[(\[]?\s*{_NUM}\s*(?:and|;)\s*{_NUM}"
    rf"|{_LEVEL}{_CI}|{_NUM}\s*(?:to|[–—−-])\s*{_NUM}|\d+:\d+"
    rf"|[\[(]\s*{_LIMITS}\s*[\])]|\d+(?:,\d+)+)"
    rf"|(?P<value>(?:{_CMP}[ \t]*)?{_NUM})", re.I,
)
_TIME = r"(?:hours?|days?|weeks?|months?|years?|minutes?|hrs?|wks?)"
_BEFORE = re.compile(
    rf"(?:\b(?:{_TIME}|age[ds]?|phase|table|figure|n|p|CI|SD|SE|IQR|df|dose)"
    r"\s*[,=:]?\s*[(\[]?|[±/×])\s*$", re.I,
)
_AFTER = re.compile(
    rf"\s*(?:(?:(?:and|or)\s+\d+\s+|[-–]?)\b{_TIME}\b|(?:mg|kg|g|mcg|μg|participants?|subjects?)\b|[/×])",
    re.I,
)
_END = re.compile(r"[ \t]*(?:$|[;)\]]|[.,](?!\d)|\(\s*p\b)", re.I)
_GAP = re.compile(r"[ \t]*(?:percent\b[ \t]*)?[)\]]?[ \t]*[,;]?[ \t]*[(\[]?[ \t]*", re.I)
_DOSE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?[ -](?:mg|mcg|μg|kg|g|ml)\b", re.I)
_SCHEDULE = re.compile(r"\bevery[ -]\d+[ -](?:weeks?|days?|months?|hours?)\b", re.I)


def _duration_value(text, start, right):
    """A measured duration is not a visit time. Keep only local explicit estimates."""
    if not re.match(rf"\s+{_TIME}\b", right, re.I):
        return False
    recent = _SPLIT.split(text[:start])[-1][-220:]
    if re.search(r"\b(?:follow[ -]?up|followed|visit|after|before|within|at|over|during|by|for)\s*$", recent, re.I):
        return False
    # Do not turn median follow-up or age into an endpoint by proximity.
    return bool(re.search(r"\b(?:median|mean)\b[^;]*\b(?:survival|duration|latency|time|delay)\b", recent, re.I)
                and not re.search(r"\b(?:follow[ -]?up|followed|age|visit)\b", recent, re.I))


@dataclass(frozen=True)
class Occurrence:
    at: tuple[int, int]
    adjacent: tuple[tuple[str, int, int], ...]

    @property
    def end(self):
        return self.adjacent[-1][2] if self.adjacent else self.at[1]


def _candidate(text, token):
    a, b = token.span()
    # Quantities in identifiers, incomplete decimals, years, time points,
    # sample sizes and explicit dispersion labels are never result IDs.
    left, right = text[max(0, a-64):a], text[b:b+64]
    return not (re.search(r"[\w.·+−×-]$|\d,$", left) or re.match(r"[\w×]|[.,·]\d", right)
                or (token[0].isdigit() and re.search(r"\b(?:arm|group)\s*$", left, re.I))
                or _BEFORE.search(left) or (_AFTER.match(right) and not _duration_value(text, a, right))
                or re.match(r"-(?:mg|mcg|μg|kg|g|ml)\b", right, re.I)
                or re.fullmatch(r"(?:18|19|20|21)\d\d", token[0]))


def occurrences(text):
    """Dense one-based IDs are assigned by the caller in this exact order."""
    tokens = list(_TOKEN.finditer(text))
    values = []
    for i, token in enumerate(tokens):
        if token.lastgroup != "value" or not _candidate(text, token):
            continue
        end, adjacent = token.end(), []
        for stat in tokens[i+1:i+3]:
            kind = stat.lastgroup
            if (kind not in ("ci", "p") or (adjacent and (kind != "p" or adjacent[0][0] != "ci"))
                    or not _GAP.fullmatch(text[end:stat.start()]) or not _END.match(text, stat.end())):
                break
            adjacent.append((kind, *stat.span()))
            end = stat.end()
        values.append(Occurrence(token.span(), tuple(adjacent)))
    return values


def literal(text, span):
    a, b = span
    return dict(text=text[a:b], at=[a, b])


# A separator can divide independent values. Require an actual boundary,
# never choose a side using the nearest label or equate two parallel lists.
_BREAK = re.compile("|".join((_VS.pattern, _JOIN.pattern, ",")), re.I)


def _start(text, end):
    return max((m.end() for m in _SPLIT.finditer(text, 0, end)), default=0)


def _windows(text, values, index):
    value = values[index]
    a, end = value.at[0], value.end
    left = _start(text, a)
    stop = _SPLIT.search(text, end)
    right = stop.start() if stop else len(text)
    if index and values[index-1].end > left:
        between = list(_BREAK.finditer(text, values[index-1].end, a))
        strong = [m for m in between if m[0] != ","]
        left = (strong or between)[-1].end() if between else a
        if not between:
            bracket = text.rfind("(", values[index-1].end, a)
            if bracket >= 0:
                left = bracket + 1
    if index+1 < len(values) and values[index+1].at[0] < right:
        split = _BREAK.search(text, end, values[index+1].at[0])
        right = split.start() if split else end
    return left, right


def _locate(text, label, role, window, first=0, start=0):
    require(any(c.isalpha() for c in label) and not _SPLIT.search(label)
            and not _VS.search(label), "invalid " + role)
    left, right = window
    spans = list(_locations(text, label))
    local = [(a, b) for a, b in spans if left <= a and b <= right]
    if local:
        require(len(local) == 1, "ambiguous " + role)
        return literal(text, local[0])
    # Shared headings remain unverified even when explicitly delimited.
    # Without a delimiter, allow only an initial endpoint reading cue.
    require(role in ("endpoint", "analysis", "time") and len(spans) == 1, "nonlocal " + role)
    a, b = spans[0]
    intro = text[:first]
    colon = intro.find(":")
    heading = b <= colon and not _SPLIT.search(intro, 0, colon)
    # A shared endpoint may follow a lead-in like 'During treatment, the mean …'.
    # Never project arm labels, analysis sets or a second endpoint over this boundary.
    opening = (role == "endpoint" and b <= first and not _SPLIT.search(intro)
               and (a == 0 or re.search(r"\b(?:mean|median|number|rate|incidence)\b", intro[:b], re.I))
               and not _JOIN.search(intro[:a]))
    require((heading or opening) and ":" not in text[left:start]
            and not any(m[0] != ";" for m in _SPLIT.finditer(text, b, start)),
            "nonlocal " + role)
    return dict(literal(text, spans[0]), scope="opening")


def _without_counts(gap):
    return re.sub(rf"{_COUNT}|{_DEC}\s*%", "", gap, flags=re.I).strip(" ()[]\t")


def _arms(text, arms, measure, window, values, index):
    value = values[index]
    left, right = window
    start, end = value.at
    # A count/rate pair can immediately precede its separate effect measure.
    # Extend only the arm search, then require punctuation, counts or rates in
    # both gaps. No intervening prose, other outcome or analysis may be skipped.
    extended = len(arms) == 2 and measure is not None and not _VS.search(text, left, right)
    if extended:
        prefix = text[:measure["at"][0]].rstrip(" ,;([")
        left = _start(prefix, len(prefix))
    pair = [_locate(text, arm, "arm", (left, right)) for arm in arms]
    for arm in arms:
        non_dose = _DOSE.sub('', _SCHEDULE.sub('', arm))
        require(not _TOKEN.search(non_dose) and not _JOIN.search(arm), "compound arm")
    if len(pair) == 1:
        a, b = pair[0]["at"]
        side = text[left:start] if b <= start else text[value.end:right]
        # Two labels can precede a parenthesized pair of durations. Neither
        # label is an independently established arm of the first number, even
        # when the first separator between values lies outside this window.
        require(not _VS.search(side) and not _JOIN.search(side)
                and not re.search(r"\b(?:than|respectively|compared|relative to|against)\b", side, re.I),
                "ambiguous arm list")
        # A lone arm must not reach across another label separator.
        gap = text[b:start] if b <= start else text[value.end:a]
        require("," not in gap or (re.search(_COUNT, gap, re.I) and gap.strip().endswith(",")),
                "detached arm")
    elif pair:
        a, b = pair[0]["at"]
        c, d = pair[1]["at"]
        gap = _without_counts(text[b:c])
        require(arms[0] != arms[1] and b < c and _VS.fullmatch(gap)
                and len(list(_VS.finditer(text, left, right))) == 1
                and (d <= start or a >= end), "pair order or connector")
        require(measure is not None, "pair without measure")
        if extended:
            m = measure["at"][0]
            require(d <= m and not _without_counts(text[d:m].rstrip(" ,;([")), "detached pair")
        if index + 1 < len(values):
            tail = text[value.end:values[index+1].at[0]]
            tail = tail.strip(" ,;()[]\t")
            require(tail and not _BREAK.fullmatch(tail), "parallel values")
        _, n = measure["at"]
        bridge = text[n:start]
        if n <= a < d <= start:
            bridge = text[n:a] + text[d:start]
        bridge = re.sub(_COUNT, "", bridge, flags=re.I)
        # A printed acronym may repeat the exact local measure (not another statistic).
        initials = ''.join(w[0] for w in re.findall(r'[a-zA-Z]+', measure['text'])).upper()
        if 2 <= len(initials) <= 6:
            bridge = re.sub(r'^\s*\(' + re.escape(initials) + r'\)', '', bridge)
        require(n <= start and re.fullmatch(r"[\s,=:()\[\]]*(?:for\s*)?(?:of|was)?[\s,=:()\[\]]*",
                                           bridge, re.I), "detached measure")
    return pair


def locate(text, values, index, row):
    """Return exact spans with unverified role names, never assigned arm roles."""
    value = values[index]
    window = _windows(text, values, index)
    labels = {}
    for role in ("endpoint", "analysis", "time", "measure"):
        label = row[role]
        if label:
            labels[role] = _locate(text, label, role, window, values[0].at[0], value.at[0])
    pair = _arms(text, row["arms"], labels.get("measure"), window, values, index)
    occupied = [value.at, *((a, b) for _, a, b in value.adjacent)]
    for item in [*labels.values(), *pair]:
        a, b = item["at"]
        require(all(b <= u or a >= v for u, v in occupied), "overlapping labels")
        require(not any(t.lastgroup != "value" or _candidate(text, t)
                        for t in _TOKEN.finditer(text, a, b)), "quantity in label")
        occupied.append((a, b))
    if pair:
        labels["arms"] = pair
    return labels
