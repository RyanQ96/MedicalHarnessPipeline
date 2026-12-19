"""Rank original lines for a bounded re-read before any answer is written.

A proposal to revisit a line never establishes that it supports a requirement.
Only the later claim checks can establish that connection.
"""
from collections import Counter
import math
import re

from .pipeline import stems


_RESULT = re.compile(r"\b(results?|findings|events?|rates?|reduction|hazard ratio|risk ratio|"
                     r"odds ratio|confidence interval|observed|occurred)\b|\d\s*%", re.I)
_METHOD = re.compile(r"\b(methods|eligible|enrolled|participants|assigned|randomi[sz]ed|"
                     r"primary (?:end ?point|outcome)|defined as|follow[- ]up)\b", re.I)


def protect(state, policy, slots):
    if policy not in ("relevance", "requirements") or state.answer or slots < 0:
        raise ValueError("Expected a draft-free retention policy and nonnegative slots")
    candidates, seen = {}, set()
    for sid in state.evidence:
        sp = state.spans[sid]
        if sp["id"] != sid or sp["key"] not in state.docs:
            raise ValueError("Broken initial source link")
        if sp["view"] == "title" or not sp["text"].strip() or sp["text"] in seen:
            continue
        candidates[sid] = sp
        seen.add(sp["text"])

    terms = {sid: set(stems(sp["text"])) for sid, sp in candidates.items()}
    counts = Counter(t for ts in terms.values() for t in ts)
    weights = {t: math.log(1 + len(terms) / n) for t, n in counts.items()}
    query = set(stems(state.question))
    facets = list(dict.fromkeys(state.plan["facets"])) or [state.question]

    def score(ts, target):
        return sum(weights[w] for w in sorted(ts & target)) / math.sqrt(max(1, len(ts)))

    raw = {sid: score(ts, query) for sid, ts in terms.items()}
    roles = {sid: [name for name, cue in (("result", _RESULT), ("methods", _METHOD))
                   if cue.search(sp["text"])] for sid, sp in candidates.items()}
    matches = {sid: [score(ts, set(stems(f))) for f in facets] for sid, ts in terms.items()}
    # For each facet, reward only improvements over the best previously seen
    # match. Separate method and result channels can nominate different lines.
    best, choices = {}, []
    remaining = list(terms)
    while remaining and len(choices) < slots:
        def gains(sid):
            return {(i, role): v - best.get((i, role), 0)
                    for i, v in enumerate(matches[sid]) for role in ("any", *roles[sid])
                    if v > best.get((i, role), 0)}

        def rank(sid):
            if policy == "relevance":
                return raw[sid], 0
            return sum(gains(sid).values()), raw[sid]

        sid = max(remaining, key=rank)
        delta = gains(sid) if policy == "requirements" else {}
        choices.append(dict(sid=sid, report=candidates[sid]["key"], relevance=raw[sid],
                            leads=[dict(facet=i, role=r, gain=g) for (i, r), g in delta.items()]))
        for i, role in delta:
            best[i, role] = matches[sid][i]
        remaining.remove(sid)

    return dict(policy=policy, slots=slots, facets=facets, choices=choices,
                unlinked=[i for i in range(len(facets)) if (i, "any") not in best]
                if policy == "requirements" else None)
