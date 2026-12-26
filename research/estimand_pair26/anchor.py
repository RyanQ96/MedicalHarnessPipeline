"""Identify one possible insertion from text and direct provenance alone."""
import re
from types import MappingProxyType

from medharness import _writer_contract as wc
from medharness import intervals, reader, report_reader, result_direction as rd
from research.context_witness26.provenance import Refusal, only, project, require
from research.estimand_guard26.review import _endpoint_anchor, _literal, _quantities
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


def _paired_groups(source, card, draft, current, obs, insert):
    """Additional comparison-only route for a result expanded into separate arm counts.

    Match both original arm labels and rates, but do not infer direction from them.
    Require a single endpoint group before the two rates, also present in both
    Writer versions, whose sole change is an explicit arm comparison at the end.
    The order and interpretation still require independent semantic verification.
    """
    require(obs['measure'] and obs['interval'], 'not an interval estimate')
    require(draft.endswith('.') and current.startswith(draft[:-1] + ' '), 'not a completion')
    for text, counting in ((source, insert), (card, insert), (draft, ''), (current, '')):
        require(_estimate(text) == obs and _COUNT.findall(text) == counting.split()
                and not rd._NEGATIVE.search(text), 'estimate or qualifier drift')
    groups = re.compile(r'\b(?:in|of) the ([\w-]+) group\b')
    names = groups.findall(source)
    require(len(names) == 2 and names == groups.findall(card) and len(set(names)) == 2,
            'arm labels')
    left, right = (re.escape(n) for n in names)
    require(re.fullmatch(rf'for {left} (?:versus|compared with|compared to) {right}\.',
                         current[len(draft):]), 'unordered or different arms')
    for name in names:
        for text in (source, card, current):
            _literal(name, text)
        require(name not in draft, 'arm in earlier clause')
    expected = _quantities(obs['point'] + ' ' + obs['interval'])
    require(_quantities(draft) == _quantities(current) == expected, 'other Writer numbers')
    rates = []
    for text in (source, card):
        arms = list(groups.finditer(text))
        pair = []
        for start, end in [(0, arms[0].start()), (arms[0].end(), arms[1].start())]:
            nums = _quantities(text[start:end])
            require(len(nums) in (1, 2) and nums[-1][2] == '%' and
                    (len(nums) == 1 or not nums[0][2]), 'group quantities')
            pair.append(nums[-1])
        require(_quantities(text[arms[-1].end():]) == expected, 'unrelated quantities')
        rates.append(pair)
    require(rates[0] == rates[1], 'arm rates')
    # Exact full words, no stem matching. Source/card may call the component an event.
    pattern = re.escape(insert) + r'([a-zA-Z]+(?: [a-zA-Z]+){2,8}?) event\b'
    endpoint = only(re.findall(pattern, source), 'event head')
    require(re.findall(pattern, card) == [endpoint] and not rd._CONTRAST.search(endpoint),
            'different endpoint')
    require(_literal(endpoint, draft) == _literal(endpoint, current), 'draft drift')
    head = draft.split(endpoint, 1)[1].split(obs['point'], 1)[0]
    require(re.fullmatch(r' (?:event|endpoint|component)(?: alone)? (?:was|is) ', head),
            'different endpoint scope')
    require(not re.search(r'\b(?:and|or|but|except|excluding|whereas|plus)\b|[;/&+]', draft, re.I),
            'compound Writer observation')
    start = _literal(endpoint, current)
    new = current[:start] + insert + current[start:]
    _endpoint_anchor([source, card], new, start, {'role': 'endpoint', 'phrase': insert.strip()}, obs)
    return start, new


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
    try:
        frame = _frame(result["text"], obs, insert)
        require(frame == _frame(proof["card"], obs, insert) == _frame(draft, obs) == _frame(old, obs),
                "different observation")
        start = _literal(frame[1], old)
        new = old[:start] + insert + old[start:]
        require(_frame(new, obs, insert) == frame, "insertion drift")
    except Refusal:
        start, new = _paired_groups(result['text'], proof['card'], draft, old, obs, insert)
    for other in positions:
        if other["position"] != pos:
            require(not any(reader._exact(obs["point"], other[k]["text"])
                            for k in ("first_draft", "candidate")), "repeated point")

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
