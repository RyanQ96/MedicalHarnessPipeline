"""Identify one possible insertion from text and direct provenance alone."""
import re
from types import MappingProxyType

from medharness import _writer_contract as wc
from medharness import intervals, reader, report_reader, result_direction as rd
from research.context_witness26.provenance import Refusal, only, project, require
from research.estimand_guard26.review import _literal, _quantities
from research.estimand_proof26 import prepare as inventory
from research.estimand_proof26.review import _estimate


RULES = {"first": "first_event", "recurrent": "recurrent_events", "total": "total_events"}
_COUNT = re.compile(r"\b(?:" + "|".join(RULES) + r")\b", re.I)

# Keep the entire introductory phrase and nominal group for exact comparison.
# Only the presentation of the measure (@) and simple linking words may vary.
_FRAME = re.compile(
    r"(?P<lead>(?:for|in|on|with|among) [^,@()]+, )?"
    r"(?:(?:the )?@ (?:for|of) |for )?"
    r"(?:the|a) (?P<phrase>[^\W\d_]+(?: [^\W\d_]+){1,12}?)"
    r"(?: endpoint)?(?: (?:occurred|had|was|were|is|has))?"
    r"(?:,? \(?(?:(?:the|a) )?@(?: (?:of|was|is))?)?", re.I)


def _frame(text, obs, insert=""):
    """Extract a complete literal anchor before a single terminal estimate."""
    require(_estimate(text) == obs and _quantities(text) ==
            _quantities(obs["point"] + " " + obs["interval"]), "estimate")
    point = _literal(obs["point"], text)
    ci = intervals._CI.search(text)
    end = ci.end() if ci else point + len(obs["point"])
    require(not text[end:].strip(" )].") and "@" not in text
            and not rd._NEGATIVE.search(text) and _COUNT.findall(text) == insert.split(),
            "conflicting reading")
    head = rd._RATIO.sub("@", text[:point]).rstrip(" ,:=")
    require(not re.search(r"\b(?:and|or|plus|but|whereas|excluding|except)\b|[;/&+]", head, re.I),
            "compound outcome")
    match = _FRAME.fullmatch(head)
    require(match and match["phrase"].startswith(insert), "no adjacent phrase")
    endpoint = match["phrase"][len(insert):]
    require(len(endpoint.split()) >= 2 and not re.search(r"\bline\b", endpoint, re.I)
            and not rd._CONTRAST.search(endpoint), "unclear endpoint")
    hit = rd._one(re.compile(rd._literal(endpoint), re.I), text)
    require(hit and _literal(insert + endpoint, text) + len(insert) == hit.start(), "ambiguous anchor")
    return match["lead"], endpoint


def _option(state, item, positions, expanded, sources):
    proof = item["proof"]
    require(proof["identity"] == "named_map" and not item["flags"], "unsafe target")
    result = only(proof["result"], "multiple results")
    require(result["id"] == proof["effect_id"] and result["view"] != "title"
            and not any(rd._RATIO.search(s["text"]) or intervals._CI.search(s["text"])
                        for s in proof["context"]), "other effect")
    obs, pos = proof["observation"], item["position"]
    modifier = only(_COUNT.findall(result["text"]), "modifier")
    require(modifier in RULES, "nonliteral modifier")
    insert = modifier + " "
    draft, old = item["first_draft"]["text"], item["candidate"]["text"]
    frame = _frame(result["text"], obs, insert)
    require(frame == _frame(proof["card"], obs, insert) == _frame(draft, obs) == _frame(old, obs),
            "different observation")
    for other in positions:
        if other["position"] != pos:
            require(not any(reader._exact(obs["point"], other[k]["text"])
                            for k in ("first_draft", "candidate")), "repeated point")

    start = _literal(frame[1], old)
    new = old[:start] + insert + old[start:]
    require(_frame(new, obs, insert) == frame, "insertion drift")
    direct = [state.spans[result["id"]]]
    context = [state.spans[s["id"]] for s in proof["context"]]
    for text in (draft, old, new):
        require(not wc.issues(dict(expanded[pos-1], text=text), sources)
                and not report_reader.guard(text, direct, context), "unsafe claim")
    patch = MappingProxyType(dict(position=pos, start=start, insert=insert,
                                  uses=tuple(item["uses"]), spans=tuple(item["candidate"]["spans"])))
    return item, new, patch


def _isolate(state, summary):
    """Select across the complete inventory, without using any subsequent review."""
    audit = inventory(state, summary)
    require(audit["status"] == "ready" and "first_draft" in summary, "incomplete pair")
    _, expanded, sources, _ = project(state, summary)
    positions = audit["positions"]
    options = []
    for item in positions:
        if "proof" in item:
            try:
                options.append(_option(state, item, positions, expanded, sources))
            except Refusal:
                continue
    return only(options, "no unique safe pair")
