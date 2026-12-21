"""D1 offline Grounded Nugget proxy. Two directions of entailment, never one shared proof.

This is a new measurement version, not an official scorer. No model or clinical data access.
For the locked file adapter see scripts.directional_eval. Never reuse B1 score files as D1 votes.
"""

from . import benchmark_metrics as bm

VERSION = "D1-directional-v1.1"
require = bm._require
PRECISION_SCHEMA = bm._obj(
    claims=bm._array(bm._obj(claim=bm.I, groups=bm._array(bm._array(bm.I)), reason=bm.S))
)


def _groups(groups, universe):
    """Check a certificate family without imposing any order among alternative proofs."""
    result = []
    for ids in groups:
        group = frozenset(ids)
        require(group and len(group) == len(ids) and group <= universe, "invalid certificate group")
        require(not any(group <= g or g <= group for g in result), "duplicate or nonminimal group")
        result.append(group)
    return result


def _roots(rows):
    roots = set()
    for i, item in enumerate(rows, 1):
        dup = item["duplicate_of"]
        require(
            type(item["id"]) is int
            and item["id"] == i
            and type(dup) is int
            and (dup == 0 or dup in roots),
            "invalid occurrence or duplicate",
        )
        if not dup:
            roots.add(i)
    return roots


def _precision(facts, canonical, votes):
    # REF => RESPONSE. No access to recall certificates, chosen proofs, or evidence verdicts.
    bm._validate(votes, PRECISION_SCHEMA)
    require(
        [v["claim"] for v in votes["claims"]] == sorted(canonical), "missing or reordered claim vote"
    )
    refs = {i: t for i, t in enumerate(facts, 1)}
    valid = {i for i, t in refs.items() if t["kind"] == "nuggets"}
    matches, touches_scored = {}, set()
    for row in votes["claims"]:
        c = row["claim"]
        groups = _groups(row["groups"], refs.keys())
        if any(g & valid for g in groups):
            touches_scored.add(c)
        paths = [[refs[i]["id"] for i in sorted(g)] for g in groups if g <= valid]
        if paths:
            matches[c] = paths
    return matches, touches_scored


def _recall(facts, canonical, supported, votes):
    # RESPONSE => REF. Any complete grounded proof suffices. Keep ALL for inspection.
    # In particular the IDs selected here are never the numerator of precision.
    require(
        [v["target"] for v in votes] == list(range(1, len(facts) + 1)), "missing or reordered fact vote"
    )
    covered, excluded, relevant = {}, set(), set()
    for target, row in zip(facts, votes, strict=True):
        require(
            all(g["minimal"] and g["same_study"] and g["all_qualifiers"] for g in row["groups"]),
            "uncertified recall group",
        )
        groups = _groups([g["claims"] for g in row["groups"]], canonical)
        live = [g for g in groups if g <= supported.keys()]
        if target["kind"] == "excluded_nuggets":
            excluded.update(*live)
        else:
            relevant.update(*groups)
            if live:
                covered[target["id"]] = sorted([sorted(supported[r] for r in group) for group in live])
    return covered, excluded - relevant


def _events(targets, occurrences, votes):
    roots = _roots(occurrences)
    require(
        [v["target"] for v in votes] == list(range(1, len(targets) + 1)),
        "missing or reordered conflict vote",
    )
    matched = {}
    for target, vote in zip(targets, votes, strict=True):
        event = vote["event"]
        if event:
            require(event in roots and event not in matched.values(), "invalid or repeated event")
            matched[target["id"]] = event
    return matched


def count(case, first, precision, recall):
    """Count a validated inventory with *both* independent semantic votes, or fail closed.

    ``groups`` in a precision vote refer to one-based positions in the private fact list;
    those in recall refer to canonical claim IDs. Do not transpose one to obtain the other.
    The file adapter separately validates sentence anchors, evidence and each response schema.
    """
    claims, events = first["claims"], first["events"]
    facts, conflicts = case["facts"], case["conflicts"]
    for targets in (facts, conflicts):
        require(len({x["id"] for x in targets}) == len(targets), "duplicate reference identity")
    require(all(x["kind"] in ("nuggets", "excluded_nuggets") for x in facts), "invalid target type")
    total = sum(t["kind"] == "nuggets" for t in facts)
    require(total > 0, "no scorable targets")
    canonical = _roots(claims)
    supported = {}
    for item in claims:
        require(type(item["supported"]) is bool, "missing or indeterminate support")
        if item["supported"]:
            supported.setdefault(item["duplicate_of"] or item["id"], item["id"])
    matches, relevant = _precision(facts, canonical, precision)
    credited = [
        dict(claim=i, occurrence=supported[i], references=matches[i])
        for i in sorted(matches.keys() & supported.keys())
    ]
    bm._validate(recall, bm.SCHEMA2)
    covered, excluded_only = _recall(facts, canonical, supported, recall["facts"])
    # B1 sample carve-out: no neutralization of ungrounded occurrences or any scored overlap.
    # Both directional decisions can now establish such overlap. Also report all-claim precision.
    # Proving a weaker excluded fact never excuses a more specific, unreferenced addition.
    reverse_excluded = {v["claim"] for v in precision["claims"] if v["groups"]}
    neutral_roots = (excluded_only & reverse_excluded) - relevant
    neutral = [
        c["id"] for c in claims if c["supported"] and (c["duplicate_of"] or c["id"]) in neutral_roots
    ]
    matched_events = _events(conflicts, events, recall["conflicts"])
    tp = len(matched_events)
    counts = dict(
        raw_output=len(claims),
        output=len(claims) - len(neutral),
        matched=len(credited),
        reference=total,
        covered=len(covered),
        unsupported=sum(not c["supported"] for c in claims),
        duplicates=len(claims) - len(canonical),
        neutralized=len(neutral),
        tp=tp,
        fp=len(events) - tp,
        fn=len(conflicts) - tp,
    )
    require(counts["matched"] <= counts["output"], "precision denominator mismatch")
    return dict(
        counts=counts,
        precision_credit=credited,
        covered_by=covered,
        neutral=neutral,
        conflicts_by=matched_events,
        supported_unmatched=sorted(supported.keys() - matches.keys() - neutral_roots),
        matched_unsupported=sorted(matches.keys() - supported.keys()),
    )
