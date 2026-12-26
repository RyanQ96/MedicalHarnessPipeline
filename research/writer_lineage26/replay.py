"""Read only the original ordered findings and the atomic check prefix."""
from collections import Counter

from research.context_witness26.provenance import INVALID, Refusal, require
from research.estimand_proof26.provenance import checked, prefix

from .adapter import Entry, Proof


_CHECKS = ("report_check", "study_check")


def _masked(event):
    """Carry only a boolean from a plain check. Never inspect the reason value."""
    if event["stage"] not in _CHECKS:
        return event
    response = event.get("response")
    masked = {}
    if (type(response) is dict and response.keys() == {"supported", "reason"}
            and type(response["supported"]) is bool):
        masked = dict(supported=response["supported"], reason="")
    # A missing candidate cannot match any row. Keep its slot for batch validation
    # without making checked()'s scan of unrelated reports fail on a missing key.
    return dict(event, response=masked, candidate=event.get("candidate"))


def _batch_order(events, pick):
    """In each pass all reads finish before mapping, and all maps precede selection."""
    mapping = False
    for n, event in enumerate(events, 1):
        stage = event["stage"]
        if stage == "scope_selection":
            if n > pick:
                break
            mapping = False
        elif stage == "report_read":
            require(not mapping and n < pick, "batch read order")
        elif stage == "study_map":
            require(n < pick, "batch map order")
            mapping = True


def _direct(state, events, papers, row, card, aliases):
    path = row["spans"]
    require(row.keys() == {"text", "spans"} and type(row["text"]) is str
            and type(path) is list and all(type(s) is str for s in path), "non-native finding")
    require(any(state.spans[s]["view"] != "title" for s in path), "metadata only")
    matches = [e for e in events if e["stage"] in _CHECKS and e.get("candidate") == row]
    require(matches, "no check for exact text and ordered path")
    require(len(matches) == 1, "ambiguous checks")
    check, = matches
    require(check.get("repair") is not True, "repaired finding")
    require(check.get("accepted") is True, "check not accepted")
    require("orientation" not in check and "orientation_span" not in check
            and check["response"], "unsupported check format")
    require(check["response"]["supported"] is True, "unsupported finding")

    # Replay the read window and graph, original pick/batch and witness, or the
    # earlier report proposal and attachment. No estimate or identity parser.
    trace, node, result, context = checked(state, events, papers, row)
    if "pick_event" in trace:
        _batch_order(events, trace["pick_event"])
    ids = card["source_ids"]
    require([aliases[a] for a in ids] == path == [sp["id"] for sp in result + context],
            "ordered source drift")
    split = len(result)
    # A report-level map edge can point at a cited line. It cannot certify trial identity.
    anchor = node["edges"].get("identity", [])
    hint = next((a for a in ids if aliases[a] in anchor), None)
    return Proof(**trace, result=tuple(ids[:split]), context=tuple(ids[split:]),
                 map_identity_alias=hint)


def inventory(state, payload, aliases, excluded):
    """Always keep native U order and the corresponding original one-based positions."""
    positions = (i for i in range(1, len(state.answer) + 1) if i not in excluded)
    cards = payload["cards"]
    counts = Counter((c["text"], tuple(c["source_ids"])) for c in cards)
    try:
        prior, papers = prefix(state.events)
        events = [_masked(e) for e in prior]
    except INVALID:
        return tuple(Entry(c["id"], i, reason="malformed history prefix")
                     for c, i in zip(cards, positions, strict=True))

    entries = []
    for card, position in zip(cards, positions, strict=True):
        try:
            require(counts[card["text"], tuple(card["source_ids"])] == 1, "duplicate original")
            proof = _direct(state, events, papers, state.answer[position-1], card, aliases)
            item = Entry(card["id"], position, proof=proof)
        except INVALID as exc:
            if isinstance(exc, Refusal):
                reason = str(exc)
            elif isinstance(exc, LookupError):
                reason = "missing replay field or source"
            else:
                reason = "malformed replay structure"
            item = Entry(card["id"], position, reason=reason)
        entries.append(item)
    return tuple(entries)
