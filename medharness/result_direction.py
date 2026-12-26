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
_ROLE = re.compile(r"\b(?:reference(?! (?:range|interval))|referent|numerator|denominator)\b", re.I)
_PAIR = r"(?:vs\.?|versus|relative to|compared (?:with|to)|against)"
_COMPARATIVE = r"\b(?:higher|lower|greater|less|more|smaller|larger)\b"
_DIRECTION = re.compile(_COMPARATIVE + r"[^;()]*?\bthan\b", re.I)
_BREAK = re.compile(r"(?<!\bvs)\.\s", re.I)


def _asserts_role(text):
    """Route assertions, including incomplete ones. Pre-effect listings are not proof."""
    measures = list(_RATIO.finditer(text))
    if not measures:
        return False
    if _ROLE.search(text) or _DIRECTION.search(text):
        return True
    for m in measures:
        tail = re.split(r"[;)]", _BREAK.split(text[m.end():], 1)[0], maxsplit=1)[0]
        if re.search(r"\b" + _PAIR + r"(?=\s)", tail, re.I):
            return True
        if re.search(r"\brelative to\b[^;]*$", text[:m.start()], re.I):
            return True
    return False


INSTRUCTION = """
Audit the orientation of the reported ratio. First read the evidence independently.
Only result_lines (1-based positions in evidence) can supply an effect. Give its
position as line and copy the entire line verbatim as quote. Extract the literal
endpoint, measure, point estimate (number only) and complete arm labels. Numerator
is the arm measured relative to reference. Basis is ordered for an explicit effect
contrast, directional for a direct comparative statement governing that ratio, or
reference for a named reference. Require both roles in the report. Then read claim
separately. For a reference-only assertion leave candidate numerator empty.
Set single_result only for one unambiguous two-arm observation across the clauses,
with the same endpoint, analysis, subgroup and time. Check negation and aliases.
Never infer roles from list order, medians, values, preference, significance or
another observation. Never calculate a reciprocal. Match requires direct support
for every asserted role on that same result. Use contradiction for a reversal and
unresolved for ambiguity or missing proof. Use zero, false and empty strings for
missing fields. Independently verify supported and reason for the whole claim."""


def schema(base):
    """Extend the original citation schema only on the disputed path."""
    def record(**fields):
        return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)

    string = {"type": "string"}
    roles = dict(endpoint=string, measure=string, estimate=string, numerator=string, reference=string,
                 basis=dict(type="string", enum=["ordered", "directional", "reference", "unresolved"]),
                 single_result={"type": "boolean"})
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
    if not _asserts_role(row["text"]):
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
_SIDE = {*_FIELDS, "basis", "single_result"}
_NEGATIVE = re.compile(r"\b(?:not|never|neither|nor|without|false|no|failed to)\b", re.I)
_VALUE = r"(?: was | of | is |[, :=]+)<estimate>"
_MEASURE = r"<measure>(?: (?:for|of) <endpoint>)?"
_ORDERED = r"(?: for | with | in | \()<numerator> " + _PAIR + r" <reference>\)?"
_DIRECT = (_COMPARATIVE + r" (?:in |with |for )?<numerator> than "
           r"(?:in |with |for )?<reference>\s*[(,] *$")
_REFERENCE = (r"(?:^|[,;(] *|\b(?:with|using) )<reference> (?:as|was|is) (?:the )?(?:reference|referent)\b"
              r"|\b(?:reference|referent)(?: arm| group)?(?: was | is |[:=] *)<reference>(?=[.,;)]|$)")


def _mark(text, side):
    """Mask repeated literal labels without using their first occurrence as their role."""
    text = text.strip()
    if (side["single_result"] is not True or _RATIO.findall(text) != [side["measure"]]
            or _NEGATIVE.search(text) or _BREAK.search(text) or re.search(r"<\w+>", text)
            or len(_DIRECTION.findall(text)) > 1):
        return ""
    locations = []
    for name in _FIELDS:
        value = side[name]
        if name == "numerator" and value == "":
            continue
        if not isinstance(value, str) or not re.search(r"\w", value) or value.strip() != value:
            return ""
        token = r"(?<![\w-])" + re.escape(value) + r"(?![\w-])"
        if name == "estimate":
            if not re.fullmatch(r"(?:\d*[.·])?\d+", value):
                return ""
            token = r"(?<![.·])" + token + r"(?![.·]\d)"
        hits = list(re.finditer(token, text))
        if not hits or (name in ("endpoint", "estimate") and len(hits) != 1):
            return ""
        locations.extend((*hit.span(), name) for hit in hits)
    pieces, end = [], 0
    for start, stop, name in sorted(locations):
        if start < end:
            return ""
        pieces.extend((text[end:start], f"<{name}>"))
        end = stop
    pieces.append(text[end:])
    return " ".join("".join(pieces).casefold().split())


def _bound(text, side):
    """Check anchors for the declared basis. Never derive roles from arm values."""
    marked = _mark(text, side)
    if not marked:
        return False
    before, after = marked.split("<measure>")
    if "<endpoint>" not in before and not re.match(r" (?:for|of) <endpoint>", after):
        return False
    # An endpoint may govern a preceding values clause. Do not bridge another
    # observation to get from that endpoint to the ratio.
    prefix = before.partition("<endpoint>")[2]
    if prefix.count(";") > 1 or re.search(r"\b(?:whereas|while|but)\b", prefix):
        return False
    if side["basis"] == "directional":
        direct = re.search(_DIRECT, before)
        if not direct or not re.match(_VALUE, after) or _ROLE.search(text):
            return False
        # A distinct subject before 'higher/lower' would change the endpoint.
        listing, _, subject = before[:direct.start()].rpartition(";")
        if ("<numerator>" in listing) != ("<reference>" in listing):
            return False
        subject = subject.strip()
        head = re.sub(r"^the | (?:was|is|were)$", "", subject).strip()
        return head == "<endpoint>" or head in side["measure"].casefold().split()
    if _DIRECTION.search(text):
        return False
    # Only carry the endpoint over a semicolon into a bare measure, never
    # a differently named outcome.
    if ";" in prefix and prefix.rsplit(";", 1)[1].strip(" (") not in ("", "the"):
        return False
    if side["basis"] == "ordered":
        if _ROLE.search(text):
            return False
        if ("<endpoint>" in before and ";" not in prefix
                and prefix.strip(" ,:(") not in ("", "the")):
            return False
        arm = _ORDERED
    elif side["basis"] == "reference":
        if (len(_ROLE.findall(text)) != 1 or not re.search(_REFERENCE, marked)
                or re.search(r"\b" + _PAIR + r"(?=\s)", after)):
            return False
        if not side["numerator"]:
            return bool(re.search(_MEASURE + _VALUE, marked))
        arm = r"(?: for | with | in )<numerator>"
    else:
        return False
    return bool(re.search(_MEASURE + arm + _VALUE, marked)
                or re.search(_MEASURE + _VALUE + arm + r"(?=[.,;)\[]|$)", marked))


def _same_arms(payload, source, candidate):
    """Check identity independently of direction. Never assign a role by elimination."""
    arms = (source["numerator"], source["reference"])
    for arm in arms:
        # A repeated parenthetical definition is insufficient to resolve an alias.
        alias = re.compile(r"\(\s*" + re.escape(arm) + r"\s*\)", re.I)
        if sum(len(alias.findall(line)) for line in payload["evidence"]) > 1:
            return False
    # A reference alone is enough. If the claim also lists arm values, require
    # both full names in that listing, in either order.
    if candidate["numerator"]:
        return True
    claim = payload["claim"]
    prefix = claim[:_RATIO.search(claim).start()]
    labels = [re.compile(r"(?<![\w-])" + re.escape(arm) + r"(?![\w-])", re.I) for arm in arms]
    if _ROLE.search(prefix) or candidate["endpoint"] not in prefix:
        return True
    between = prefix.partition(candidate["endpoint"])[2].strip(" ,:;(")
    return between in ("", "the") or all(label.search(between) for label in labels)


def validate(payload, response):
    """Return a direction verdict only. Generic entailment remains independently mandatory."""
    if not isinstance(payload, dict) or "result_lines" not in payload:
        return "unresolved"
    if not isinstance(response, dict) or set(response) != {
            "source", "candidate", "orientation", "supported", "reason"}:
        return "unresolved"
    source, candidate = response["source"], response["candidate"]
    if (type(response["supported"]) is not bool or not isinstance(response["reason"], str)
            or not isinstance(source, dict) or set(source) != _SIDE | {"line", "quote"}
            or not isinstance(candidate, dict) or set(candidate) != _SIDE):
        return "unresolved"
    line, quote = source["line"], source["quote"]
    if (type(line) is not int or line not in payload["result_lines"]
            or quote != payload["evidence"][line - 1] or not source["numerator"]
            or not _bound(quote, source) or not _bound(payload["claim"], candidate)):
        return "unresolved"
    if any(source[k].casefold() != candidate[k].casefold() for k in ("endpoint", "measure", "estimate")):
        return "unresolved"

    num, ref = source["numerator"].casefold(), source["reference"].casefold()
    claimed_num, claimed_ref = candidate["numerator"].casefold(), candidate["reference"].casefold()
    if (num == ref or claimed_ref not in (num, ref) or not _same_arms(payload, source, candidate)
            or (claimed_num and {claimed_num, claimed_ref} != {num, ref})):
        return "unresolved"
    if claimed_ref == num or response["orientation"] == "contradiction":
        return "contradiction"
    return "match" if response["orientation"] == "match" else "unresolved"
