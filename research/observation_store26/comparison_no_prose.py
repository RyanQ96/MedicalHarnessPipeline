"""Offline W1 ablation on pinned S47 survivors. No decisions, inference or I/O."""

from hashlib import sha256

from medharness import _writer_contract as wc

from . import adapter, comparison_matrix as cm, comparison_units as cu

__all__ = ["prepare", "expand"]


def _plain(value):
    """Only the exact decoded types used here, including keys, before equality checks."""
    if type(value) is dict:
        return all(type(k) is str and _plain(v) for k, v in value.items())
    if type(value) is list:
        return all(_plain(v) for v in value)
    return type(value) is str or type(value) is int or value is None


def _proposal(matrix, units):
    # Matrix insertion order is numeric M order. Gaps are expected between survivors.
    ranks = {(row["left"], row["right"]): i for i, row in enumerate(matrix.values(), 1)}
    wc.require(type(units) is dict and 1 <= len(units) <= cm._MAX_UNITS, "survivors")
    previous, rows = 0, []
    for i, (pid, unit) in enumerate(units.items(), 1):
        wc.require(pid == f"P{i}" and type(unit["sides"]) is list, "unit order or sides")
        left, right = (side["card"] + ":" + side["result"] for side in unit["sides"])
        rank = ranks[left, right]
        wc.require(rank > previous, "matrix order")
        previous = rank
        rows.append(dict(left=left, right=right, outcome=unit["outcome"],
                         comparison=unit["comparison"]))
    return dict(units=rows)


def _replay(payload, roles, units, prior_writer_sha256):
    try:
        wc.require(_plain(payload) and _plain(roles) and _plain(units)
                   and type(prior_writer_sha256) is str, "input types")
        wc.require(payload.keys() == {"question", "cards", "sources"}, "projection")
        cards, sources = payload["cards"], payload["sources"]
        wc.require(all(c["id"] == f"U{i}" for i, c in enumerate(cards, 1)), "card order")
        used = {s for c in cards for s in c["source_ids"]}
        wc.require(sources.keys() == used == {f"S{i+1}" for i in range(len(sources))},
                   "source inventory")

        review = cm.review(payload, roles)
        wc.require(review and review[1]["paths"] == roles, "ineligible or dropped roles")
        matrix = review[1]["matrix"]
        proposal = _proposal(matrix, units)
        original, _ = cu.prepare(payload, roles, proposal)
        # cu checks locators, report identity, both collision rules and the original
        # budgets. Compare the whole projection too, since its whitelist drops extras.
        wc.require(original and original[1] == dict(payload, comparison_units=units),
                   "lossy replay")
        raw = wc.wire("write", *original)
        digest = sha256(raw).hexdigest()
        if digest != prior_writer_sha256:
            return None, dict(status="pin_mismatch"), None

        # Take the paths from cu.prepare's detached projection, including unpaired cards.
        system, data, schema = original
        paths = [dict(id=c["id"], source_ids=c["source_ids"]) for c in data["cards"]]
        request = system, dict(data, cards=paths), schema
        wire = wc.wire("write", *request)
        if not adapter._fits(wire, "write"):
            return None, dict(status="writer_limit"), None
        audit = dict(status="ready", cards=len(cards), sources=len(sources), pairs=len(matrix),
                     accepted=len(units), prior_writer_bytes=len(raw), writer_bytes=len(wire),
                     prior_writer_sha256=digest, writer_sha256=sha256(wire).hexdigest())
        return request, audit, proposal
    except adapter._INVALID:
        return None, dict(status="invalid_input"), None


def prepare(payload, roles, units, prior_writer_sha256):
    """Return the W1 triple with all lead text removed, or None, plus a closed audit."""
    request, audit, _ = _replay(payload, roles, units, prior_writer_sha256)
    return request, audit


def expand(payload, roles, units, prior_writer_sha256, draft):
    """Revalidate even for U-only drafts, then delegate the entire decode to S46."""
    request, audit, proposal = _replay(payload, roles, units, prior_writer_sha256)
    wc.require(request is not None, "invalid frozen comparison")
    try:
        wc.require(_plain(draft), "draft types")
    except RecursionError:
        raise ValueError("invalid Writer draft") from None
    native, log = cu.expand(payload, roles, proposal, draft)
    audit["selected"] = log["selected"]
    return native, audit
