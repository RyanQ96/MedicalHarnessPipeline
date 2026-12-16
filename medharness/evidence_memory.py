"""Reconstruct citation history offline from one Harness trace.

Span IDs are local to the trace. Losing a citation does not establish that a fact
was lost, and keeping one does not establish that it supports the new sentence.
"""


def from_trace(trace):
    """Link writer selections and sentence citations to their original documents.

    Event indexes are zero-based. The values of `cited` are one-based sentence
    numbers within that compose event's answer (or trace.answer for `final`).
    Each delta compares to the preceding composition. A span cited again after
    a gap is both newly_cited and reappeared. Selection order is writer order.
    """
    documents, spans, rounds = {}, {}, []
    previous, seen = set(), set()

    def remember(sid):
        if sid in spans:
            return
        source = trace["spans"][sid]
        key = source["key"]
        if key not in documents:
            doc = trace["docs"][key]
            documents[key] = dict(pmid=doc.get("pmid"), pmcid=doc.get("pmcid"))
        spans[sid] = dict(key=key, view=source["view"], section=source.get("section"), text=source["text"])

    def citations(answer):
        nonlocal previous
        cited = {}
        for number, sentence in enumerate(answer, 1):
            for sid in dict.fromkeys(sentence["spans"]):
                remember(sid)
                cited.setdefault(sid, []).append(number)
        current = set(cited)
        new = current - previous
        delta = dict(cited=cited, newly_cited=sorted(new), reappeared=sorted(new & seen),
                     retained=sorted(current & previous), dropped=sorted(previous - current))
        previous = current
        seen.update(current)
        return delta

    selected, select_event, action = [], None, None
    for i, event in enumerate(trace["events"]):
        if event["stage"] == "action":
            a = event["action"]
            action = dict(kind=a["kind"], target=a.get("target"))
        elif event["stage"] == "select":
            selected, select_event = list(event["spans"]), i
            for sid in selected:
                remember(sid)
        elif event["stage"] == "compose":
            # No-evidence composition logs sentences=0 and omits answer.
            rounds.append(dict(select_event=select_event, compose_event=i, action=action,
                               selected=selected, kept_previous=event.get("kept_previous", False),
                               **citations(event.get("answer", []))))
            action = None

    final = citations(trace["answer"])
    return dict(qid=trace["qid"], documents=documents, spans=spans, rounds=rounds, final=final)
