"""Prepare one unverified, report-local Study Map alternative before checking."""

from copy import deepcopy
from hashlib import sha256
import re

from medharness import report_identity, report_reader, scope_synthesis, study_binding


# A comma inside the descriptor is legal only in a bounded, coordinated list.
_NAME = r"[A-Z][a-z]{2,}(?: [A-Z][a-z]{2,}){0,2}"
_LEAD = re.compile(
    r"In the (?:(?:split|subgroup) analysis of the )?"
    r"(?P<year>[1-9][0-9]{3}) "
    rf"(?P<label>(?:{_NAME}(?:, {_NAME}, and {_NAME})? )?)"
    r"(?:trial|study|report)(?: of [A-Za-z]+(?:[ -][A-Za-z]+){0,9})?, "
    r"(?P<body>\S.*)"
)
_UNSAFE_LABEL = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?|"
    r"spring|summer|autumn|fall|winter|season\w*|quarter\w*|annual|calendar|fiscal|"
    r"baseline|observ\w*|follow\w*|enrol\w*|recruit\w*|screen\w*|period|wave|cohort|"
    r"admission\w*|visit\w*|measurement\w*|collection|treatment|exposure|outcome\w*|"
    r"age\w*|old|dose\w*|dosing|units?|milligrams?|grams?|phase|version|number|code|identifier|"
    r"and|or|through|until|since|from|during|after|before|between|to)\b", re.I
)
_HEAD = re.compile(r"\b(?:trials?|study|studies|reports?|papers?|publications?)\b", re.I)


def _offset(text, year):
    lead = _LEAD.fullmatch(text)
    if (not lead or lead["year"] != year or text.count(year) != 1
            or re.search(r"(?<![.\d])\d{4}", text[lead.end("year"):])
            or len(_HEAD.findall(text)) != 1 or re.search(r"\bsame\b", text, re.I)
            or scope_synthesis._QUANTITY.match(text[lead.end("year"):])
            or _UNSAFE_LABEL.search(lead["label"].replace(", and ", ", "))
            or re.search(r"[.!?]\s|\r|\n", text) or not re.search(r"\w+ .*\w", lead["body"])):
        return None
    return lead.start("year")


def _year(document, key):
    if (type(document) is not dict or document.get("key", key) != key
            or document.get("pmid", key) not in (None, "", key)):
        return None
    year = document.get("year")
    if type(year) is int and 1000 <= year <= 9999:
        return str(year)
    if type(year) is str and re.fullmatch(r"[1-9][0-9]{3}", year):
        return year
    return None


def _id(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z0-9_.:#-]+", value)


def _original(node, row, spans):
    """Invert the local line numbers and require an exact native graph round trip."""
    if (type(node) is not dict or type(row) is not dict or type(spans) is not dict
            or node.get("stage", "study_map") != "study_map" or node.get("error") is not None
            or type(node["findings"]) is not list or not 1 <= len(node["findings"]) <= 7
            or node["findings"].count(row) != 1
            or type(node["sources"]) is not list or not _id(node["key"])
            or type(node["edges"]) is not dict or type(node["name"]) is not str
            or type(node["registrations"]) is not dict):
        return False
    key = node["key"]
    lines = []
    for sid in node["sources"]:
        if not _id(sid):
            return False
        sp = spans.get(sid)
        if (type(sp) is not dict or sp["id"] != sid or sp["key"] != key
                or sp["view"] not in ("title", "abstract")
                or type(sp["text"]) is not str or not sp["text"].strip()
                or ("#" in sid and sid.partition("#")[0] != key)
                or (sid.endswith("#t") and sp["view"] != "title")
                or (re.search(r"#a[0-9]+$", sid) and sp["view"] != "abstract")):
            return False
        sp["text"].encode("utf-8")
        lines.append(sp)

    index = {sp["id"]: i for i, sp in enumerate(lines, 1)}
    if any(type(links) is not list or len(links) != 1 for links in node["edges"].values()):
        return False
    fields = {role: index[links[0]] for role, links in node["edges"].items()}
    fields["name"] = node["name"]
    fields["findings"] = []
    for finding in node["findings"]:
        if (type(finding) is not dict or type(finding["text"]) is not str
                or type(finding["result"]) is not list or type(finding["context"]) is not list
                or type(finding["bindings"]) is not dict):
            return False
        fields["findings"].append(dict(text=finding["text"],
                                       result=[index[i] for i in finding["result"]],
                                       context=[index[i] for i in finding["context"]]))
    rebuilt = study_binding.graph(lines, fields)
    return (node.keys() <= rebuilt.keys() | {"stage", "seconds", "usage", "error"}
            and all(node[k] == v for k, v in rebuilt.items()))


def _ambiguous(node, spans, year):
    if len(node["registrations"]) > 1 or year in node["name"]:
        return True
    names = set()
    for sid in node["sources"]:
        text = spans[sid]["text"]
        if (study_binding._MULTI.search(text) or report_identity._MULTIPLE.search(text)
                or any(year in label for label in report_reader._labels(text))):
            return True
        names.update(study_binding._TRIAL.findall(text))
    return len(names) > 1 or any(year in name for name in names)


def prepare(node, row, spans, document):
    """Return (native request, new proposal, audit). Never invoke a verifier."""
    def skip(reason):
        return None, None, dict(status="skipped", reason=reason)

    try:
        if not _original(node, row, spans):
            return skip("invalid_map")
        year = _year(document, node["key"])
        if year is None:
            return skip("invalid_document")

        results, context, flags = study_binding.witness(node, row, spans)
        if flags != ["number"]:
            return skip("original_flags")
        original = row["text"]
        offset = _offset(original, year)
        if offset is None or _ambiguous(node, spans, year):
            return skip("unsafe_label")
        if any(year in sp["text"] for sp in results + context):
            return skip("linked_year")

        changed = original[:offset] + original[offset + 5:]
        edited = dict(row, text=changed)
        new_results, new_context, flags = study_binding.witness(node, edited, spans)
        if flags != []:
            return skip("edited_flags")
        result_ids = [sp["id"] for sp in results]
        context_ids = [sp["id"] for sp in context]
        path = result_ids + context_ids
        if (result_ids != row["result"] or context_ids[:len(row["context"])] != row["context"]
                or len(set(path)) != len(path) or not set(path) <= set(node["sources"])
                or any(spans[i] != sp for i, sp in zip(path, results + context))
                or new_results != results or new_context != context):
            return skip("witness_drift")

        request = study_binding.check_request({}, changed, new_results, new_context)
        proposal = dict(text=changed, spans=path)
        audit = dict(status="ready", reason="report_year", year=year, offset=offset,
                     original_sha256=sha256(original.encode("utf-8")).hexdigest(),
                     changed_sha256=sha256(changed.encode("utf-8")).hexdigest(),
                     result_ids=result_ids, context_ids=context_ids)
        return deepcopy(request), proposal, audit
    except (ValueError, TypeError, LookupError, AttributeError, ArithmeticError, RecursionError):
        return skip("invalid_input")
