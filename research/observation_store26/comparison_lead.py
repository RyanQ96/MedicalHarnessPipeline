"""Attach one unverified pre-W1 lead to a pinned S47 comparison. No I/O."""

from copy import deepcopy
from hashlib import sha256
import re

from medharness import _writer_contract as wc

from . import adapter, comparison_no_prose as cp, comparison_units as cu

__all__ = ["prepare", "expand"]

# wc.issues catches S references and numeric citations. Check other identifiers
# even when their digits occur in an excerpt.
_IDENTIFIER = re.compile(r"\b(?:[SUPM]\d+|PMID|PMCID|PMC\d+|DOI)\b", re.I)


def _fits_side(path, side, cards, sources):
    result = side["result"]
    if result not in path or sources[path[0]]["record_id"] != sources[result]["record_id"]:
        return False
    # Each membership test advances the same iterator. A side can have other
    # results before or after its chosen S, absent from side["context"].
    remaining = iter(cards[side["card"]])
    return all(s in remaining for s in path)


def _match(data, lead):
    wc.require(type(lead) is dict and len(lead) == 2 and all(type(k) is str for k in lead)
               and lead.keys() == {"text", "paths"}, "lead")
    text, paths = lead["text"], lead["paths"]
    wc.require(type(text) is str and 24 <= len(text) <= 650 and text == text.strip()
               and text.isprintable() and not _IDENTIFIER.search(text), "lead text")
    wc.require(type(paths) is list and len(paths) == 2, "lead paths")
    cards = {card["id"]: card["source_ids"] for card in data["cards"]}
    sources = data["sources"]
    for path in paths:
        wc.require(type(path) is list and 0 < len(path) <= len(sources)
                   and all(type(s) is str for s in path) and path in cards.values(),
                   "complete ordinary path")

    # Count units, never aliases. Both paths must fit in the supplied order.
    matches = [
        pid for pid, unit in data["comparison_units"].items()
        if all(_fits_side(path, side, cards, sources)
               for path, side in zip(paths, unit["sides"], strict=True))
    ]
    if len(matches) != 1:
        return None, "ambiguous" if matches else "no_match"
    row = dict(text=text, source_ids=paths[0] + paths[1])
    wc.require(not wc.issues(row, sources), "lead issues")
    return matches[0], "ready"


def _prepare(payload, roles, units, prior_writer_sha256, lead):
    if lead is None:
        return None, dict(status="no_lead"), None
    try:
        # Discard the ablated triple. Only the validated survivor proposal is reusable.
        _, replay, proposal = cp._replay(payload, roles, units, prior_writer_sha256)
        if proposal is None:
            return None, dict(status=replay["status"]), None
        original, _ = cu.prepare(payload, roles, proposal)
        wc.require(original is not None, "original Writer")
        prior = wc.wire("write", *original)
        if sha256(prior).hexdigest() != prior_writer_sha256:
            return None, dict(status="pin_mismatch"), None

        system, data, schema = original
        pid, status = _match(data, lead)
        if pid is None:
            return None, dict(status=status), None
        body = deepcopy(data)
        body["comparison_units"][pid]["unverified_lead"] = lead["text"]
        request = system, body, schema
        wire = wc.wire("write", *request)
        if not adapter._fits(wire, "write"):
            return None, dict(status="writer_limit"), None
        audit = dict(status="ready", unit=pid, prior_writer_sha256=prior_writer_sha256,
                     writer_sha256=sha256(wire).hexdigest(), prior_writer_bytes=len(prior),
                     writer_bytes=len(wire))
        return request, audit, proposal
    except adapter._INVALID:
        return None, dict(status="invalid_input"), None


def prepare(payload, roles, units, prior_writer_sha256, lead):
    """Return a detached Writer triple or None, plus a text-free audit."""
    request, audit, _ = _prepare(payload, roles, units, prior_writer_sha256, lead)
    return request, audit


def expand(payload, roles, units, prior_writer_sha256, lead, draft):
    """Revalidate even for ordinary drafts and decode against the original proposal."""
    request, audit, proposal = _prepare(payload, roles, units, prior_writer_sha256, lead)
    wc.require(request is not None, "invalid comparison lead")
    try:
        wc.require(cp._plain(draft), "draft types")
    except RecursionError:
        raise ValueError("invalid Writer draft") from None
    native, log = cu.expand(payload, roles, proposal, draft)
    audit["selected"] = log["selected"]
    return native, audit
