"""First study check: independently select role mentions, never a direction vote."""
import json
import re

from . import result_direction as rd, result_selection as rs


INSTRUCTION = """
Read each side independently. Select the source_id of one unambiguous result
and choose source_numerator and source_reference from source_mentions on that
line. The numerator is the group measured relative to the reference. Then
select the claim_id and choose claim_reference from claim_mentions for the
reference the claim actually asserts, even if wrong. Use the exact occurrences
that state roles, never an earlier tally. IDs and [start,end,text] windows are
pointers, not answers. Never infer roles from listing order, numbers, preference
or benefit. Do no arithmetic. Use unknown for missing, ambiguous or conflicting
choices. Decide same_observation independently of order: require the same
endpoint, groups, population, timing and analysis. A reversal can still describe
the same observation. If asked, confirm endpoint_equivalent only if every
component and qualifier is preserved. Separately judge supported and reason for
the entire claim against all intact evidence, including outside the windows."""


def schema(base, payload):
    def choice(key):
        return dict(type="string", enum=[*payload[key], "unknown"])

    fields = dict(source_id=choice("source_options"), source_numerator=choice("source_mentions"),
                  source_reference=choice("source_mentions"), claim_id=choice("claim_options"),
                  claim_reference=choice("claim_mentions"), same_observation={"type": "boolean"})
    if rs._needs_comparison(payload):
        fields["endpoint_equivalent"] = {"type": "boolean"}
    fields.update(base["properties"])
    return dict(type="object", properties=fields, required=list(fields), additionalProperties=False)


def _mentions(key, option, text):
    """Offer exactly the occurrences the checker can accept; retain all text.

    The complete role interval, not an arm name or a preferred direction,
    determines eligibility. Both source labels remain available to both
    role fields in the same name-sorted order, plus the unknown option.
    """
    names = [rd._literal(n) for n in (option.numerator, option.reference) if n]
    start, end, _ = option.window['role']
    hits = re.compile('|'.join(names), re.I).finditer(text, start, end)
    return {f"{key}@{m.start()}": rs._span(text, *m.span())
            for m in sorted(hits, key=lambda m: m[0].casefold())}


def _build(claim, result, context):
    if not rd._RATIO.search(claim) or not rd._ROLE.search(claim):
        return None, "no_reference_ratio"
    if (not 1 <= len(result) <= 4 or any(s["view"] not in ("abstract", "fulltext") for s in result)
            or len({s["id"] for s in result + context}) != len(result + context)):
        return None, "invalid_links"
    # S<n> is a result-first candidate position, never a report line number.
    payload = dict(evidence=[s["text"] for s in result + context],
                   result_lines=list(range(1, len(result) + 1)), claim=claim)
    sources, claims = rs._options(payload, between=True)
    if not claims or claims["C1"].numerator:
        return None, "unsupported_reference"
    if len(sources) != 1:
        return None, "multiple_sources" if sources else "no_source"
    (sid, source), = sources.items()
    candidate = claims["C1"]
    if not rs._source_proven(source, payload["evidence"]):
        return None, "ambiguous_source"
    if any(source.window[k][2].casefold() != candidate.window[k][2].casefold()
           for k in ("measure", "estimate")):
        return None, "different_ratio"
    text = payload["evidence"][source.window["line"] - 1]
    payload.update(source_options=rs._windows(sources), claim_options=rs._windows(claims),
                   source_mentions=_mentions(sid, source, text), claim_mentions=_mentions("C1", candidate, claim))
    return (payload, sources, candidate), "targeted"


def enabled(cfg):
    settings = (cfg or {}).get("study_binding")
    return (isinstance(settings, dict) and settings.get("question_conditioned") is True
            and settings.get("direction_selection") is True)


def repair_enabled(cfg):
    return enabled(cfg) and cfg["study_binding"].get("role_repair") is True


def reference_edit(claim, result, context, orientation_span):
    """Local proof and sole possible splice. No previous or proposed model fields."""
    built, _ = _build(claim, result, context)
    if not built:
        return None
    payload, sources, candidate = built
    (source,) = sources.values()
    line = source.window["line"]
    mentions = payload["source_mentions"]
    if (result[line - 1]["id"] != orientation_span or len(mentions) != 2
            or len(payload["claim_mentions"]) != 1
            or rs._compare(sources, source, candidate, payload["evidence"],
                           rs._needs_comparison(payload)) != "contradiction"):
        return None
    # Verify occurrences, not just names: earlier tallies are never editable.
    refs = [k for k in mentions if _selected(mentions, k, source, source.reference)]
    if len(refs) != 1 or not any(_selected(mentions, k, source, source.numerator) for k in mentions):
        return None
    (start, end, old), = payload["claim_mentions"].values()
    if old != candidate.reference or old.casefold() == source.reference.casefold():
        return None
    revised = claim[:start] + source.reference + claim[end:]
    return payload, refs[0], revised


def prepare(cfg, claim, result, context):
    """Return (selector payload or None, text-free route code) for a guarded witness."""
    if not enabled(cfg):
        return None, "disabled"
    built, reason = _build(claim, result, context)
    return (built[0] if built else None), reason


def _selected(menu, key, option, label):
    # An identical name elsewhere on this very line is not a role witness.
    span = menu.get(key)
    left, right, _ = option.window["role"]
    return span and left <= span[0] < span[1] <= right and span[2] == label


def validate(payload, response, claim, result, context):
    """Rebuild against the trusted witness. This returns orientation, not approval."""
    built, _ = _build(claim, result, context)
    if not built or not isinstance(response, dict):
        return "unresolved"
    expected, sources, candidate = built
    # Compare the entire JSON contract, including context and integer coordinates (1 != true).
    if payload != expected or json.dumps(payload, sort_keys=True) != json.dumps(expected, sort_keys=True):
        return "unresolved"
    strings = {"source_id", "source_numerator", "source_reference", "claim_id", "claim_reference", "reason"}
    compare = rs._needs_comparison(expected)
    fields = strings | {"same_observation", "supported"}
    if compare:
        fields.add("endpoint_equivalent")
    if (set(response) != fields or not all(isinstance(response[k], str) for k in strings)
            or response["same_observation"] is not True or type(response["supported"]) is not bool
            or (compare and response["endpoint_equivalent"] is not True)):
        return "unresolved"
    source = sources.get(response["source_id"])
    mentions = expected["source_mentions"]
    if (not source or response["claim_id"] != "C1"
            or not _selected(mentions, response["source_numerator"], source, source.numerator)
            or not _selected(mentions, response["source_reference"], source, source.reference)
            or not _selected(expected["claim_mentions"], response["claim_reference"], candidate, candidate.reference)):
        return "unresolved"
    return rs._compare(sources, source, candidate, expected["evidence"], compare)
