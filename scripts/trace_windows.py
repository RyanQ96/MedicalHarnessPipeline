"""Read the evidence available at expansion time from live or frozen traces."""


def expansion_spans(events):
    """Return the ordered window for a single expansion without modifying the trace.

    Older selection events shared their list with the live state. On the narrow
    path, claim verification appended citations to that list. The three separate
    membership lists preserve the original window but lack its display order.
    Accept a longer log only when later claim decisions explain the entire tail.
    """
    matches = [i for i, e in enumerate(events) if e["stage"] == "select"
               and ("acquired" in e or "revisited" in e)]
    if len(matches) != 1:
        raise ValueError("Expected one expansion selection")
    index = matches[0]
    event = events[index]
    if any(not isinstance(event.get(k), list) for k in ("retained", "acquired", "revisited", "spans")):
        raise ValueError("Incomplete expansion selection")
    members = event["retained"] + event["acquired"] + event["revisited"]
    expected = set(members)
    window = event["spans"][:len(members)]
    if len(expected) != len(members) or set(window) != expected:
        raise ValueError("Expansion membership disagrees with the logged prefix")
    tail = event["spans"][len(members):]
    if tail:
        additions = []
        for later in events[index + 1:]:
            if later["stage"] == "select":
                break
            if later["stage"] == "claim_decision" and later.get("result"):
                additions.extend(sid for sid in later["result"]["spans"] if sid not in expected)
        if tail != list(dict.fromkeys(additions)):
            raise ValueError("Expansion tail does not match later verified citations")
    return window
