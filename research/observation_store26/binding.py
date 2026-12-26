"""Locate literals. These checks establish addresses and local structure, never entailment."""

import re

from medharness._writer_contract import require


CONDITIONS = ("study", "population", "analysis", "time", "endpoint")
FIELDS = (*CONDITIONS, "arm", "reference", "measure", "estimate", "uncertainty")

# Protect whole quantities even at the edges of a supplied disambiguating quote.
_NUMBER = re.compile(
    r"(?:[<>≤≥]=?\s*)?(?:[+−-]\s*)?(?:\d+(?:[.,·]\d+)*|\.\d+)"
    r"(?:[eE][+−-]?\d+)?(?:/\d+)?(?:\s*[%‰])?"
)
_SPLIT = re.compile(r"[;\n]|\b(?:whereas|while|but)\b|(?<!\bvs)[.!?]\s+(?=[A-Z])", re.I)
_VS = re.compile(r"\b(?:vs\.?|versus|compared (?:with|to)|relative to)(?=\s|$)", re.I)
_JOIN = re.compile(r"\b(?:and|or)\b", re.I)
_PARALLEL = re.compile("|".join((_SPLIT.pattern, _VS.pattern, _JOIN.pattern, ",")), re.I)


def _clean(quote):
    return quote == quote.strip() and any(c.isalnum() for c in quote)


def _locations(text, quote):
    """Yield exact half-open character ranges without splitting tokens or quantities."""
    require(_clean(quote), "empty or padded literal")
    protected = set()
    for m in _NUMBER.finditer(text):
        protected.update(range(m.start() + 1, m.end()))
    start = text.find(quote)
    while start != -1:
        end = start + len(quote)
        if (start not in protected and end not in protected
                and not (start and text[start-1].isalnum() and quote[0].isalnum())
                and not (end < len(text) and text[end].isalnum() and quote[-1].isalnum())):
            yield start, end
        start = text.find(quote, start + 1)


def _one(text, quote, field):
    places = _locations(text, quote)
    first = next(places, None)
    require(first is not None, "unlocated " + field)
    require(next(places, None) is None, "ambiguous " + field)
    return first


def _needs(question, needs):
    endpoints = set()
    for need in needs:
        name = need["endpoint"]
        require(name not in endpoints, "repeated need")
        endpoints.add(name)
        phrases = [name, *need["conditions"]]
        require(len(phrases) == len(set(phrases)), "duplicate question phrase")
        for phrase in phrases:
            require(any(_locations(question, phrase)), "unlocated need")


def _ordered(text, arm, reference):
    """Only an explicit, contiguous ordered pair can nominate a reference."""
    first = _one(text, arm, "arm")
    second = _one(text, reference, "reference")
    gap = text[first[1]:second[0]]
    require(first[1] < second[0] and _VS.fullmatch(gap.strip()) is not None,
            "contrast order")


def _local_values(row, line, clause, spans):
    """One focal value with its own adjacent uncertainty, never a pair of arm rates."""
    _, b = spans["estimate"]
    estimate = row["estimate"]
    numbers = list(_NUMBER.finditer(estimate))
    require(len(numbers) <= 1, "compound estimate")
    if numbers:
        number = numbers[0]
        unit = estimate[number.end():]
        require(number.start() == 0 and not re.search(r"[,;:()\[\]]", unit), "estimate bounds")
        if row["kind"] == "contrast":
            require(row["measure"], "missing contrast measure")
    else:
        require(any(c.isalpha() for c in estimate), "missing observation")

    # A unit, terminal period or leading bracket alone doesn't resolve two
    # copies of the same value. Require a unique surrounding phrase with a
    # second local role, even when the proposed estimate includes extra text.
    anchor = numbers[0][0] if numbers else estimate
    if len(list(_locations(line, anchor))) > 1:
        require(len(spans) > 1 and row["clause"], "unresolved repetition")
        _one(clause, anchor, "repeated value")
        _one(line, clause.strip(" .,;:()[]"), "surrounding phrase")

    for role in ("arm", "reference"):
        label = row[role]
        if label:
            # Don't let an entire arm value masquerade as a comparator label.
            for m in _NUMBER.finditer(label):
                trailing = m.end() == len(label) and (not m.start() or label[m.start()-1].isspace())
                require(not m[0].endswith(("%", "‰")) and not (
                    row["kind"] == "contrast" and trailing), "quantity in arm label")
    for role in ("analysis", "time", "measure", "study"):
        if row[role]:
            require(any(c.isalpha() for c in row[role]), "bare quantity as " + role)

    if "uncertainty" in spans:
        start, end = spans["uncertainty"]
        gap = clause[b:start]
        require(start >= b and re.fullmatch(r"[\s,:(\[]*", gap), "detached uncertainty")
        # A second, bare scalar after a comma is not an interval. Require a
        # bracket, uncertainty symbol, range, or explicit statistical label.
        u = row["uncertainty"]
        require("(" in gap or "[" in gap or u.startswith(("(", "[", "±"))
                or len(list(_NUMBER.finditer(u))) > 1
                or re.match(r"(?:CI|SD|SE|IQR|CrI|p)\b", u, re.I), "unlabelled uncertainty")
        b = end
    require("," not in clause[b:].rstrip(" ,."), "trailing clause")


def _result(row, line):
    kind = row["kind"]
    require(bool(row["arm"]) == (kind != "single")
            and bool(row["reference"]) == (kind == "contrast"), "arm roles")
    clause = row["clause"] or line
    require(len(clause) <= 280 and not _SPLIT.search(clause), "split result clause")
    left, right = _one(line, clause, "clause")
    # Don't crop away a competing number. Only separate arm observations
    # may split a list of parallel values into their own windows.
    boundary = _SPLIT if kind == "contrast" else _PARALLEL
    before = boundary.split(line[:left])[-1]
    after = boundary.split(line[right:], maxsplit=1)[0]
    require(not _NUMBER.search(before) and not _NUMBER.search(after), "clipped value")
    spans = {}
    for role in FIELDS:
        literal = row[role]
        if not literal:
            continue
        # A single explicit heading can name the endpoint on several arm clauses.
        if (role == "endpoint" and line.startswith(literal + ":")
                and left >= len(literal) + 1 and literal not in clause):
            require(_clean(literal) and not _SPLIT.search(literal), "endpoint heading")
            continue
        spans[role] = _one(clause, literal, role)

    a, b = spans["estimate"]
    _local_values(row, line, clause, spans)
    if kind == "contrast":
        require(len(list(_VS.finditer(clause))) == 1, "contrast connector")
        _ordered(clause, row["arm"], row["reference"])
        require(b <= spans["arm"][0] or a >= spans["reference"][1], "split contrast")
    else:
        require(not _VS.search(clause), "mixed arms")

    # Keep every supplied role local. In particular a nearby second value may
    # not stand in for uncertainty or be skipped on the way to another arm.
    last = 0
    for start, end in sorted(spans.values()):
        require(start >= last, "overlapping roles")
        gap = clause[last:start]
        require(not _NUMBER.search(gap) and not _JOIN.search(gap), "intervening result")
        last = end
    require(not _NUMBER.search(clause[last:]) and not _JOIN.search(clause[last:]),
            "extra result")
    return [left, right], [left + a, left + b]


def _cues(row, sources, allowed):
    """Keep possible definitions separate. They cannot complete an observation."""
    cues = []
    used = set()
    for cue in row["context"]:
        sid, role, quote = cue["source"], cue["role"], cue["quote"]
        require(sid in allowed and sid != row["result"], "context path or role")
        src = sources[sid]
        require(src["record_id"] == sources[row["result"]]["record_id"]
                and src["view"] != "title", "context source")
        require(role not in used and not row[role], "duplicate condition")
        require(not _SPLIT.search(quote) and not _JOIN.search(quote), "split context")
        start, end = _one(src["text"], quote, "context")
        require(row["arm"] or row["population"] or row["study"], "unlinked context")
        for field in ("arm", "study", "population", "analysis", "time"):
            if row[field]:
                _one(quote, row[field], "context link")
        if row["reference"]:
            require(len(list(_VS.finditer(quote))) == 1, "context connector")
            _ordered(quote, row["arm"], row["reference"])
        else:
            require(not _VS.search(quote), "other arm in context")
        cues.append(dict(source=sid, role=role, at=[start, end]))
        used.add(role)
    return cues


def _binding(row, needs, paths, sources, roles):
    card, sid = row["card"], row["result"]
    require(row["need"] <= len(needs), "unknown need")
    path = paths[card]
    require(sid in path and sources[sid]["view"] != "title", "result path")
    typed = roles.get(card)
    if typed is not None:
        require(sid in typed["result"], "context as result")
    window, at = _result(row, sources[sid]["text"])
    cues = _cues(row, sources, typed["context"] if typed is not None else path)
    proposal = dict(need=row["need"], card=card, result=sid, kind=row["kind"],
                    origin="result_pointer" if typed else "lead", window=window, at=at)
    proposal.update({k: row[k] for k in FIELDS if row[k]})
    if cues:
        proposal["context"] = cues
    return proposal


def bind(payload, roles, reply):
    """Reject a bad need table globally, isolate bad observations and conflicting anchors."""
    needs = reply["needs"]
    _needs(payload["question"], needs)
    paths = {c["id"]: c["source_ids"] for c in payload["cards"]}
    candidates, invalid = [], []
    for i, row in enumerate(reply["observations"], 1):
        try:
            item = _binding(row, needs, paths, payload["sources"], roles)
        except ValueError as exc:
            invalid.append(dict(row=i, reason=str(exc)))
        else:
            candidates.append((i, item))

    # Different clauses or arms on one source are fine. Do not resolve a
    # collision by order of arrival, or count the same estimate twice via two Us.
    bindings = []
    for i, item in candidates:
        a, b = item["at"]
        if any(i != j and other["result"] == item["result"]
               and a < other["at"][1] and other["at"][0] < b for j, other in candidates):
            invalid.append(dict(row=i, reason="overlapping estimates"))
        else:
            bindings.append(item)
    bindings.sort(key=lambda x: (int(x["card"][1:]), paths[x["card"]].index(x["result"]), x["at"]))
    return bindings, sorted(invalid, key=lambda r: r["row"])
