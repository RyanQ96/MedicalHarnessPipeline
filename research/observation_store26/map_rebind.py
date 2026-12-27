"""S57 offline diagnostic. Expose authenticated context after W1, before explicit W2."""

from copy import deepcopy
from hashlib import sha256

from medharness import _writer_contract as wc, comparison_completion as cc

from . import adapter, condition_recovery as cr, revision_delta as delta

__all__ = ["prepare"]

_ROLES = {"population", "intervention", "comparator", "conditions"}


def _preflight(payload, uses, first, pin, options, evidence):
    # Replay the native paths and authenticate W2 without constructing an S56 review.
    _, prior = cr.prepare(payload, uses, first, pin, [])
    wc.require(prior["status"] == "no_options", "original binding")
    cr._validate(payload["sources"], first, options)
    wc.line(options).encode()  # Also check text that will never reach W2.
    wc.require(type(evidence) is list and len(evidence) == len(options), "alignment")
    seen = {}
    for option, edge in zip(options, evidence):
        wc.require(delta._object(edge, {"roles", "retained", "blocked"})
                   and type(edge["retained"]) is bool and type(edge["blocked"]) is bool, "edge")
        roles = edge["roles"]
        wc.require(type(roles) is list and len(roles) <= len(_ROLES)
                   and all(type(r) is str and r in _ROLES for r in roles)
                   and len(roles) == len(set(roles)), "roles")
        key = cr._key(option["source"]), option["anchor"]
        facts = frozenset(roles), edge["retained"], edge["blocked"]
        wc.require(seen.setdefault(key, facts) == facts, "conflicting edge")


def _reason(edge, key, visible, path, original):
    if not edge["roles"]:
        return "no_roles"
    if edge["blocked"]:
        return "blocked"
    if edge["retained"]:
        return "retained"
    if key in visible:
        return "visible"
    if any(original[s]["record_id"] != key[0] for s in path):
        return "multiple_reports"
    return "applied"


def _refs(row, sources):
    return tuple(dict.fromkeys(sources[s]["record_id"] for s in row["source_ids"]))


def _bind(original, first, options, evidence):
    # Never use additions for visibility, anchors or report eligibility.
    visible = {cr._key(src) for src in original.values()}
    sources = {sid: src.copy() for sid, src in original.items()}
    added, actions = {}, []
    extensions = [[] for _ in first]
    for i, (option, edge) in enumerate(zip(options, evidence), 1):
        pos, src = option["position"] - 1, option["source"]
        key = cr._key(src)
        reason = _reason(edge, key, visible, first[pos]["source_ids"], original)
        action = dict(index=i, reason=reason)
        actions.append(action)
        if reason == "applied":
            if key not in added:
                added[key] = f"S{len(sources) + 1}"
                sources[added[key]] = src.copy()
            extensions[pos].append(added[key])
            action["source_id"] = added[key]

    # Rebuild each position separately, even when two input rows share a list.
    rows = [dict(text=row["text"], source_ids=row["source_ids"] + suffix)
            for row, suffix in zip(first, extensions)]
    wc.require(len(rows) == len(first) and all(
        new["text"] == old["text"]
        and new["source_ids"][:len(old["source_ids"])] == old["source_ids"]
        and _refs(new, sources) == _refs(old, original)
        for old, new in zip(first, rows)), "binding drift")
    return sources, rows, actions


def prepare(payload, uses, first, prior_complete_sha256, options, evidence):
    """Return a native W2 triple only for a changed, in-budget binding. Never send it."""
    try:
        _preflight(payload, uses, first, prior_complete_sha256, options, evidence)
        sources, rows, actions = _bind(payload["sources"], first, options, evidence)
    except ValueError:
        return None, None, None, dict(status="invalid_input", mask="", actions=[])

    mask = "".join("1" if a["reason"] == "applied" else "0" for a in actions)
    audit = dict(status="unchanged", mask=mask, actions=actions,
                 prior_complete_sha256=prior_complete_sha256)
    if "1" not in mask:
        return None, sources, rows, audit

    triple = cc.request(payload["question"], sources, rows, explicit=True)
    wire = wc.wire("write", *triple)
    audit["proposed_complete_sha256"] = sha256(wire).hexdigest()
    if not adapter._fits(wire, "write"):
        # Reject the entire proposal. No partial binding or usable alias escapes.
        audit.update(status="over_budget", mask="0" * len(actions))
        for action in actions:
            if action.pop("source_id", None) is not None:
                action["reason"] = "over_budget"
        return None, None, None, audit

    audit["status"] = "ready"
    # Native excerpts point into sources. Isolate the returned request from later edits.
    return deepcopy(triple), sources, rows, audit
