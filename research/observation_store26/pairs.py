"""S25. Optional report routes over the exact S24e.1 first Writer request."""

from collections import Counter, defaultdict
from itertools import combinations

from medharness import _writer_contract as wc
from research.writer_lineage26 import Request

from . import adapter as base, choices

__all__ = ["render", "audit"]

_GUIDE = """

Optional routes group anchors by report and result S. Read each [number ID, original U]
separately, even on a shared line. For a route use result_pointer from two reports under
across, excluding except_pairs. A lead cannot supply a side. context_by_U maps each U
carrying that S as a result to its own context. Choose one sufficient U per side. Never
borrow conditions or count alternative paths twice. Verify study identity, overlap and
comparability yourself. The index establishes none of them. Consider other evidence too.

Answer the requested comparison directly. When warranted, state the contrast in one
sentence with both U IDs in uses. Ground each side in its own excerpts, preserving its
population, endpoint, time and other necessary conditions. Distinguish a descriptive
difference in reported findings from evidence of a treatment difference. Never infer
interaction from separate significance tests or derive a hazard or ratio from absolute
observations. If a direct comparison is unwarranted, keep supported observations
separate. Keep each clinical result independently checkable even if it takes more space."""


def _routes(state, native, review, bindings, info):
    # Import lazily like the projection, whose native reader loads the index module.
    from medharness import relation_witnesses as witnesses

    payload, aliases, _ = native
    sources = payload["sources"]
    roles = review.data["roles"]
    paths = defaultdict(dict)
    contexts = set()
    for card, role in roles.items():
        contexts.update(role["context"])
        for sid in role["result"]:
            paths[sid][card] = role["context"]

    # Inspect the signed menu even on abstention. Registry evidence stays
    # private. Index nominations never determine a source's role on a card.
    menu = review.data["menu"]
    offered = [v["result"] for v in menu if paths.get(v["result"])]
    reports = {sources[s]["record_id"]: state.spans[aliases[s]]["key"] for s in offered}
    _, identities = witnesses.index(state, payload, aliases)
    indexed = {r: key for r, key in reports.items() if key in identities}
    groups, checked, leads = {}, defaultdict(set), []
    for b in bindings:
        sid, card, origin = b["result"], b["card"], b["origin"]
        report = sources[sid]["record_id"]
        lines = groups.setdefault(report, {})
        line = lines.setdefault(sid, dict(context_by_U=paths[sid]))
        line.setdefault(origin, []).append([b["id"], card])
        if origin == "result_pointer":
            wc.require(card in paths[sid], "result path")
            checked[report].add(" ".join(sources[sid]["text"].casefold().split()))
        else:
            wc.require(origin == "lead" and card not in roles, "unexpected origin")
            leads.append([sid, b["id"], card])

    # Compare reports only. Even with distinct registrations, copied result
    # lines cannot by themselves provide two sides.
    blocked, repeated, partners = [], [], set()
    for a, b in combinations(indexed, 2):
        if not witnesses.distinct((indexed[a], indexed[b]), identities):
            blocked.append([a, b])
        elif a in checked and b in checked:
            if checked[a] & checked[b]:
                repeated.append([a, b])
            else:
                partners.update((a, b))

    counts = Counter(b["result"] for b in bindings)
    info.update(offered=len(menu), offered_checked=len(offered), offered_reports=list(reports),
                unknown_identity=[r for r in reports if r not in indexed], conflicts=blocked,
                dual_role=sorted(contexts.intersection(paths)),
                alternatives=[s for s, cards in paths.items() if len(cards) > 1],
                leads=leads, checked_reports=len(checked), repeated_results=repeated,
                shared_lines=[s for s in counts if counts[s] > 1], routable_reports=len(partners))
    if not partners:
        return None
    routes = dict(across={r: lines for r, lines in groups.items() if r in partners})
    separate = {r: lines for r, lines in groups.items() if r not in partners}
    if separate:
        routes["separate"] = separate
    exceptions = [pair for pair in blocked + repeated if partners.issuperset(pair)]
    if exceptions:
        routes["except_pairs"] = exceptions
    return routes


def _prepare(state, native, sent, reply):
    args = state, native, sent, reply
    original = choices.render(*args)
    prior = choices.validate(*args)
    info = dict(status="no_op", reason=prior["reason"], invalid=prior["invalid"],
                independence="unknown", selected=len(prior["bindings"]))
    if original is None or prior["reason"] == "unavailable_or_stale":
        return original, info
    try:
        review = choices.offer(state, native)
        wc.require(review and review.wire == sent, "offer")
        routes = _routes(state, native, review, prior["bindings"], info)
        if not prior["bindings"]:
            return original, info
        if prior["invalid"]:
            info["reason"] = "invalid_rows"
            return original, info
        if not routes:
            info["reason"] = "no_bilateral_route"
            return original, info
        system = original.system + _GUIDE
        data = dict(original.data, routes=routes)
        wire = wc.wire("write", system, data, original.schema)
        info.update(original_bytes=len(original.wire), proposed_bytes=len(wire))
        if not base._fits(wire, "write"):
            info["reason"] = "route_budget"
            return original, info
        info.update(status="proposed", reason="routes")
        return Request(system, data, original.schema, wire), info
    except base._INVALID:
        info["reason"] = "invalid_input"
        return original, info


def render(state, native, sent, reply) -> Request | None:
    """Return a detached W1 or the exact S24e.1 fallback."""
    return _prepare(state, native, sent, reply)[0]


def audit(state, native, sent, reply) -> dict:
    """Replay the same decision without returning a Writer payload."""
    return _prepare(state, native, sent, reply)[1]
