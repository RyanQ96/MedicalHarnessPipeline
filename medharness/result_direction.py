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
Audit the reported ratio source first. Select one 1-based line from result_lines
in evidence. Independently extract the report's endpoint, measure, point estimate
(number only), numerator (arm measured relative to reference) and reference.
Then extract only what the claim asserts. Use exact text on each side, including
complete labels. Use the same literal endpoint and arm labels on both sides if
available without discarding a scientific qualifier. Exclude the article 'the'
from arm labels; keep the arm or group descriptor. Do not shorten a composite
endpoint. In each quote copy the shortest unique continuous phrase showing
the roles, with each asserted arm once. Include the comparison word (ordered),
comparative and than (directional), or explicit reference marker (reference).
Require both source roles. Only for a reference-only claim leave numerator empty.
Never infer order from values, medians, preference or benefit. Never invert a ratio.
Set single_result only if the full text on that side unambiguously links all
fields to one two-arm result. Resolve earlier endpoint mentions and anaphora.
Check for negation, intervening outcomes and conflicting aliases in the originals.
Set same_observation only if both describe the same endpoint, groups, analysis,
population and timing, considering identity independently of order. Use only
explicitly defined aliases. Mark reversed roles contradiction even for identical
numbers. Use match only for proven agreement, otherwise unresolved. Use zero,
false and empty strings for missing proof. Independently verify supported and
reason for the whole claim."""


def schema(base):
    """Extend the original citation schema only on the disputed path."""
    def record(**fields):
        return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)

    string = {"type": "string"}
    roles = dict(quote=string, endpoint=string, measure=string, estimate=string, numerator=string, reference=string,
                 basis=dict(type="string", enum=["ordered", "directional", "reference", "unresolved"]),
                 single_result={"type": "boolean"})
    return record(source=record(line={"type": "integer", "minimum": 0}, **roles),
                  candidate=record(**roles), same_observation={"type": "boolean"},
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


_FIELDS = ("quote", "endpoint", "measure", "estimate", "numerator", "reference")
_SIDE = {*_FIELDS, "basis", "single_result"}
_NEGATIVE = re.compile(r"\b(?:not|never|neither|nor|without|false|no|failed to)\b|n['’]t\b", re.I)
_NUMBER = re.compile(r"(?<![\w.·-])(?:\d*[.·])?\d+(?![\w%-]|[.·]\d)")
_CONTRAST = re.compile(r"\b" + _PAIR + r"(?=\s)", re.I)


def _literal(value):
    return r"(?<![\w-])" + re.escape(value) + r"(?![\w-])"


def _one(pattern, text, start=0, end=None):
    """Unique occurrence, retaining coordinates and boundaries in the original."""
    hits = [m for m in re.compile(pattern).finditer(text, start) if end is None or m.end() <= end]
    return hits[0] if len(hits) == 1 else None


def _gap(text, left, right, allowed="", *, interval=False):
    """Only local connector words between two anchors, in the specified order."""
    if not left or not right or left.end() > right.start():
        return False
    gap = text[left.end():right.start()]
    if interval:
        # Permit numeric uncertainty between the point and a later anchor.
        gap = re.sub(r"\d+(?:[.·]\d+)?", "", gap)
        allowed += " ci interval confidence to"
    if _BREAK.search(gap) or (";" in gap and not interval):
        return False
    return set(re.findall(r"\w+", gap.casefold())) <= set(allowed.split())


def _linked(text, endpoint, measure, estimate, arms):
    """Do not transfer a nearby outcome across an unexplained change of subject."""
    direction = _DIRECTION.search(text)
    end = direction.start() if direction else measure.start()
    # Validate earlier arm listings even when the endpoint follows the estimate.
    before = endpoint.end() <= end
    prefix = text[endpoint.end() if before else 0:end]
    hits = [list(re.finditer("|".join(map(_literal, names)), prefix, re.I)) for names in arms]
    if any(hits):
        if not all(hits):
            return False
        # A second "for" target inside the listing must identify a known arm.
        starts = {m.start() for group in hits for m in group}
        if any(m.end() not in starts for m in re.finditer(r"\bfor\s+", prefix, re.I)):
            return False
        prefix = prefix[max(group[-1].end() for group in hits):]
    if not before:
        left = estimate if estimate.end() <= endpoint.start() else measure
        return _gap(text, left, endpoint, "for of the in", interval=left is estimate)
    # Only the local gap after a list or the endpoint matters. Permit a generic
    # anaphor and magnitude, but no words naming a competing outcome.
    # A tally may state the endpoint just before a new clause describing
    # its relative rate. Only bridge an exact count predicate with no
    # intervening qualifier, secondary event, list or new population.
    if direction and re.search(r"\b(?:events?|cases?|episodes?) of (?:\w+ )?$", text[:endpoint.start()], re.I):
        prefix = re.sub(r"^\s+(?:occurred|were (?:recorded|observed|reported))\s*;\s*", "", prefix, count=1, flags=re.I)
    words = set(re.findall(r"[^\W\d_]+", prefix.casefold()))
    if direction:
        words -= set("it this that risk rate odds hazard probability likelihood chance frequency incidence "
                     "outcome result value was were is by".split())
    return words <= {"the", "respectively"}


def _bound(text, side, arms):
    """Bind each declared role to one selected mention in this original text."""
    if (side["single_result"] is not True or _NEGATIVE.search(text)
            or any(side[k].strip() != side[k] or not re.search(r"\w", side[k])
                   for k in _FIELDS if k != "numerator" or side[k] != "")):
        return False
    quote = _one(_literal(side["quote"]), text)
    endpoint = _one(_literal(side["endpoint"]), text)
    measure = _one(_RATIO, text)
    if not quote or not endpoint or not measure or measure.group() != side["measure"]:
        return False
    estimate = _NUMBER.search(text, measure.end())
    if (not estimate or estimate.group() != side["estimate"]
            or re.search(r"[;(]|\b(?:interval|CI)\b", text[measure.end():estimate.start()], re.I)):
        return False
    ref = _one(_literal(side["reference"]), text, *quote.span())
    num = _one(_literal(side["numerator"]), text, *quote.span()) if side["numerator"] else None
    if not ref or (side["numerator"] and not num):
        return False
    anchors = sorted((m for m in (endpoint, measure, estimate, num, ref) if m), key=lambda m: m.start())
    if any(a.end() > b.start() for a, b in zip(anchors, anchors[1:])):
        return False
    # The point must belong to this measure, never a later quantity or interval.
    left = anchors[anchors.index(estimate) - 1]
    if not _gap(text, left, estimate, "was is of"):
        return False
    if not _linked(text, endpoint, measure, estimate, arms):
        return False
    if (re.search(r"\b(?:arm|group)\s+$", text[:ref.start()], re.I)
            or re.match(r"\s+(?!(?:was|is|as|for)\b)\w", text[ref.end():], re.I)):
        return False

    # Role anchors must govern the selected mentions, even with earlier lists.
    basis = side["basis"]
    directions = _DIRECTION.findall(text)
    pairs = list(_CONTRAST.finditer(text, measure.end()))
    markers = list(_ROLE.finditer(text))
    if basis == "directional":
        comparative = _one(re.compile(_COMPARATIVE, re.I), text, *quote.span())
        than = _one(re.compile(r"\bthan\b", re.I), text, *quote.span())
        links = "in for with among on the"
        return (len(directions) == 1 and not markers and not pairs
                and _gap(text, comparative, num, links) and _gap(text, num, than)
                and _gap(text, than, ref, links) and _gap(text, ref, measure))
    left = estimate if num and estimate.end() <= num.start() else measure
    if directions or (num and not _gap(text, left, num, "for in with")):
        return False
    if basis == "ordered":
        return (not markers and len(pairs) == 1 and _gap(text, num, pairs[0])
                and _gap(text, pairs[0], ref))
    if basis != "reference" or pairs or len(markers) != 1:
        return False
    marker = markers[0]
    if (marker.group().casefold() == "numerator" or not quote.start() <= marker.start() < quote.end()
            or (num and not re.search(r"\b(?:for|in|with)\s+$", text[:num.start()], re.I))):
        return False
    if ref.end() <= marker.start():
        # Mere proximity on the left does not license a backward reference.
        if (not _gap(text, ref, marker, "as the was is")
                or not re.search(r"\b(?:as|was|is)\b", text[ref.end():marker.start()], re.I)):
            return False
    elif not _gap(text, marker, ref, "arm group was is"):
        return False
    first = min(marker, ref, key=lambda m: m.start())
    if first.start() < measure.start():
        return not _BREAK.search(text[first.start():measure.start()])
    left = next(m for m in reversed(anchors) if m.end() <= first.start())
    return _gap(text, left, first, "with using the", interval=left is estimate)


def _names(label, evidence):
    """Only direct, unique parenthetical aliases in the original citations."""
    aliases = re.findall(_literal(label) + r"[ \t]*\(([\w-]+)\)", evidence, re.I)
    if len(set(aliases)) > 1:
        return set()
    names = {label.casefold(), *(a.casefold() for a in aliases)}
    if any(len(re.findall(r"\(\s*" + re.escape(n) + r"\s*\)", evidence, re.I)) > 1 for n in names):
        return set()
    return names


def validate(payload, response):
    """Return a direction verdict only. Generic entailment remains independently mandatory."""
    if not isinstance(payload, dict) or "result_lines" not in payload:
        return "unresolved"
    if not isinstance(response, dict) or set(response) != {
            "source", "candidate", "same_observation", "orientation", "supported", "reason"}:
        return "unresolved"
    source, candidate = response["source"], response["candidate"]
    if (type(response["supported"]) is not bool or not isinstance(response["reason"], str)
            or response["same_observation"] is not True
            or response["orientation"] not in ("match", "contradiction", "unresolved")
            or not isinstance(source, dict) or set(source) != _SIDE | {"line"}
            or not isinstance(candidate, dict) or set(candidate) != _SIDE
            or any(not isinstance(side[k], str) for side in (source, candidate) for k in _FIELDS)):
        return "unresolved"
    line = source["line"]
    if (type(line) is not int or not 1 <= line <= len(payload["evidence"])
            or line not in payload["result_lines"] or not source["numerator"]):
        return "unresolved"

    evidence = "\n".join(payload["evidence"])

    def names(side, key):
        return _names(side[key], evidence) if side[key] else set()

    num, ref = names(source, "numerator"), names(source, "reference")
    claimed = names(candidate, "reference")
    if (not num or not ref or num & ref or bool(claimed & num) == bool(claimed & ref)
            or not names(source, "endpoint") & names(candidate, "endpoint")
            or any(source[k].casefold() != candidate[k].casefold() for k in ("measure", "estimate"))
            or not _bound(payload["evidence"][line - 1], source, (num, ref))
            or not _bound(payload["claim"], candidate, (num, ref))):
        return "unresolved"
    if candidate["numerator"]:
        other = names(candidate, "numerator")
        if other & claimed or not other & (ref if claimed & num else num):
            return "unresolved"
    if claimed & num or response["orientation"] == "contradiction":
        return "contradiction"
    return "match" if response["orientation"] == "match" else "unresolved"
