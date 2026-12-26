"""Pure, opt-in ratio orientation check for single-report Reconsider recovery."""
import re


# These expressions route a dispute. Neither the wording nor its polarity is evidence.
_DISPUTE = re.compile(
    r"\b(?:revers\w*|invert\w*|inversion|inverse|reciprocal|swap\w*|flip\w*|"
    r"orientation|direction\w*|numerator|denominator|reference (?:arm|group|category)|"
    r"(?:arm|group|comparison|comparator|treatment)[ -]order|order of (?:the )?(?:arms|groups)|"
    r"(?:as|is|was|wrong|different) (?:the )?reference)\b", re.I)
_RATIO = re.compile(
    r"\b(?:(?i:(?:(?:hazard|risk|odds|rate|effect) )?ratio|relative risk)|"
    r"(?:a|c|s)?(?:HR|RR|OR|IRR))\b")

INSTRUCTION = """
Audit the orientation of the reported ratio. First read the evidence independently.
Only result_lines (1-based positions in evidence) can supply an effect. Give its
position as line. Copy one complete contiguous clause as quote, including the full
endpoint, ratio measure, point estimate and explicit arm roles for that estimate.
Copy each field literally from that quote. Use the number alone for estimate.
Then extract the candidate fields separately and literally from claim. Numerator is
the arm measured relative to reference. Set explicit true only for a direct statement
of those roles for this effect. Do not infer them from list order, medians, absolute
values, treatment preference, significance, another endpoint, or the claim itself.
Never calculate a reciprocal. Preserve negation, subgroup, timing and analysis.
Use match only for the same endpoint, measure, estimate and ordered arms with explicit
support and no conflicting result. Use contradiction for an explicit reversal on the
same result. Use unresolved for ambiguous roles, missing context, uncertain aliases,
or multiple candidate effects. Use zero, false and empty strings for absent fields.
Independently return supported and reason for the whole claim as instructed."""


def schema(base):
    """Extend the original citation schema only on the disputed path."""
    def record(**fields):
        return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)

    string = {"type": "string"}
    roles = dict(endpoint=string, measure=string, estimate=string, numerator=string,
                 reference=string, explicit={"type": "boolean"})
    return record(source=record(line={"type": "integer", "minimum": 0}, quote=string, **roles),
                  candidate=record(**roles),
                  orientation=dict(type="string", enum=["match", "contradiction", "unresolved"]),
                  **base["properties"])


def _disputed(events, cid):
    reasons = {}
    for event in events:
        stage = event["stage"]
        if stage in ("scope_merge", "scope_review"):
            break
        if stage not in ("scope_revision", "scope_appeal") or event.get("error"):
            continue
        for item in (event.get("response") or {}).get("violations", []):
            if item["id"] == cid and item["reason"].strip():
                reasons.setdefault(stage, []).append(item["reason"])
    return len(reasons) == 2 and any(_DISPUTE.search(r) for group in reasons.values() for r in group)


def _results(history, spans, original, row):
    """Require an unambiguous original result/context split before any title addition."""
    path = original["spans"]
    ids = row["spans"]
    if (row["text"] != original["text"] or not path or len(set(ids)) != len(ids)
            or ids[:len(path)] != path or len(ids) > len(path) + 1
            or any(spans[i]["view"] != "title" for i in ids[len(path):])):
        return []
    key = spans[path[0]]["key"]
    if any(spans[i]["key"] != key or spans[i]["id"] != i for i in ids):
        return []

    windows, splits = set(), set()
    for e in history:
        stage = e["stage"]
        if e.get("key") != key or e.get("error"):
            continue
        if stage in ("report_read", "study_map") and set(path) <= set(e.get("sources") or []):
            windows.add(stage)
        if (stage not in ("report_check", "study_check") or e.get("candidate") != original
                or e.get("accepted") is not True or e.get("flags")):
            continue
        result = e.get("result_ids")
        read = "report_read" if stage == "report_check" else "study_map"
        if (read not in windows or not isinstance(result, list) or not 1 <= len(result) <= 4
                or path[:len(result)] != result or e.get("context_ids", path[len(result):]) != path[len(result):]
                or any(spans[i]["view"] not in ("abstract", "fulltext") for i in result)):
            return []
        splits.add(len(result))
    return list(range(1, splits.pop() + 1)) if len(splits) == 1 else []


def prepare(events, spans, cid, row):
    """For a selected CHECK, return the source payload or None for the unchanged call.

    row includes the optional title. Empty result_lines means no usable proof.
    """
    if not _RATIO.search(row["text"]):
        return None
    for i in range(len(events) - 1, -1, -1):
        pool = events[i]
        if pool["stage"] == "scope_pool":
            if cid not in pool["eligible"] or not _disputed(events[i+1:], cid):
                return None
            result = _results(events[:i], spans, pool["candidates"][cid], row)
            return dict(evidence=[spans[s]["text"] for s in row["spans"]],
                        result_lines=result, claim=row["text"])
    return None


_FIELDS = ("endpoint", "measure", "estimate", "numerator", "reference")
_CLAUSE_BREAK = re.compile(r";|(?<!\bvs)\.(?=\s)", re.I)


def _quoted(line, quote):
    """Do not crop a qualification, decimal or neighboring result into the witness."""
    if not isinstance(quote, str) or not quote.strip() or line.count(quote) != 1:
        return False
    return any(part.strip().removesuffix(".") == quote.strip().removesuffix(".")
               for part in _CLAUSE_BREAK.split(line))


def _explicit(text, fields):
    """Check literal, disjoint anchors and a direct ratio construction on each side."""
    if (fields.get("explicit") is not True or _CLAUSE_BREAK.search(text)
            or any(f"<{k}>" in text.casefold() for k in _FIELDS)
            or _RATIO.findall(text) != [fields["measure"]]):
        return False
    locations = []
    for name in _FIELDS:
        value = fields.get(name)
        if not isinstance(value, str) or not re.search(r"\w", value) or value != value.strip():
            return False
        token = r"(?<![\w-])" + re.escape(value) + r"(?![\w-])"
        if name == "estimate":
            token = r"(?<![.·])" + token + r"(?![.·]\d)"
        hits = list(re.finditer(token, text))
        if len(hits) != 1:
            return False
        locations.append((*hits[0].span(), name))
    if not re.fullmatch(r"(?:\d*[.·])?\d+", fields["estimate"]):
        return False
    # Mask only literal fields. Require the contrast to modify the effect itself.
    # A separate ordered list or two arm values cannot establish this relation.
    pieces, end = [], 0
    for start, stop, name in sorted(locations):
        if start < end:
            return False
        pieces.extend((text[end:start].casefold(), f"<{name}>"))
        end = stop
    phrase = "".join(pieces) + text[end:].casefold()
    measure = r"(?:<endpoint>(?:[:,]? (?:the )?|\s+\()<measure>|<measure> (?:for|of) <endpoint>)"
    value = r"(?: was | of | is |[, :=]+)<estimate>"
    pair = r"(?: for | with | in | \()<numerator> (?:vs\.?|versus|relative to|compared (?:with|to)) <reference>\)?"
    reference = r"<reference> (?:as|was|is) (?:the )?reference\b"
    if re.search(reference, phrase):
        pair = r"(?: for | with | in )<numerator>"
    # An arm at the end of the construction must not be a prefix of a longer label.
    end_arm = r"(?=\s*(?:$|[.,;)\[]))"
    return bool(re.search(measure + "(?:" + pair + value + "|" + value + pair + end_arm + ")", phrase))


def validate(payload, response):
    """Return a direction verdict only. Generic entailment remains independently mandatory."""
    if not isinstance(payload, dict) or "result_lines" not in payload:
        return "unresolved"
    if not isinstance(response, dict) or set(response) != {
            "source", "candidate", "orientation", "supported", "reason"}:
        return "unresolved"
    source, candidate = response["source"], response["candidate"]
    if (type(response["supported"]) is not bool or not isinstance(response["reason"], str)
            or not isinstance(source, dict) or set(source) != {*_FIELDS, "line", "quote", "explicit"}
            or not isinstance(candidate, dict) or set(candidate) != {*_FIELDS, "explicit"}):
        return "unresolved"
    line, quote = source["line"], source["quote"]
    if (type(line) is not int or line not in payload["result_lines"]
            or not _quoted(payload["evidence"][line - 1], quote)
            or not _explicit(quote, source) or not _explicit(payload["claim"], candidate)):
        return "unresolved"
    if any(source[k].casefold() != candidate[k].casefold() for k in ("endpoint", "measure", "estimate")):
        return "unresolved"

    def pair(side):
        return side["numerator"].casefold(), side["reference"].casefold()

    a, b = pair(source), pair(candidate)
    if a[0] == a[1] or b[0] == b[1]:
        return "unresolved"
    if a == b[::-1] or response["orientation"] == "contradiction":
        return "contradiction"
    return "match" if a == b and response["orientation"] == "match" else "unresolved"
