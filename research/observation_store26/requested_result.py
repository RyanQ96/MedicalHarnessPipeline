"""Opt-in W1 instruction replacement on a pinned, unmodified native B request."""

from copy import deepcopy
from hashlib import sha256

from medharness import _writer_contract as wc

from . import adapter
from .comparison_no_prose import _plain
from .comparison_units import _native

__all__ = ["prepare"]

# 105d398. Refuse to stack this edit on a different instruction even if repinned.
_WRITE_SHA256 = "e1753e14aca31b385ebb1527bcba5af166fba9dd226e753db89993ba64939367"
_ORIGINAL = """Use as few complete sentences as needed, at most ten. Preserve the important results and conditions even
when combining or rephrasing them. Do not pad, copy a list of findings, or invent an answer to a gap."""
_DIRECTIVE = """Organize the answer around each distinct requested scientific result and its governing conditions.
Avoid grouping unrelated facts by paper. Write connected, direct prose in at most ten sentences.
Keep linked arm values, direction and needed qualifiers together. Give each distinct endpoint, time
or analysis its own clear statement. When warranted, compare findings for the same outcome in one
sentence that states and cites both sides. Use only enough attribution to identify each study
unambiguously. Preserve every requested or scientifically material condition, statistic, uncertainty,
exception and caveat. Omit incidental details, methods and secondary results unless requested or
material. Never sacrifice scientific meaning, study distinctions, uncertainty or source boundaries
for brevity. Avoid lists and one sentence per number. Never invent missing results."""


def prepare(payload, prior_writer_sha256):
    """Return a detached (system, body, schema) or None, plus a text-free audit."""
    try:
        wc.require(type(prior_writer_sha256) is str and _plain(payload), "input types")
        # _native checks paths and metadata but would silently drop extra fields.
        wc.require(_native(payload) == payload, "lossy projection")
        cards, sources = payload["cards"], payload["sources"]
        wc.require(all(c["id"] == f"U{i}" for i, c in enumerate(cards, 1)), "card order")
        used = {s for c in cards for s in c["source_ids"]}
        wc.require(sources.keys() == used == {f"S{i+1}" for i in range(len(sources))},
                   "source inventory")
        if not cards:
            return None, dict(status="no_evidence")

        schema = wc.schema(payload, "B")
        prior = wc.wire("write", wc.WRITE, payload, schema)
        if sha256(prior).hexdigest() != prior_writer_sha256:
            return None, dict(status="pin_mismatch")
        wc.require(sha256(wc.WRITE.encode()).hexdigest() == _WRITE_SHA256
                   and wc.WRITE.count(_ORIGINAL) == 1, "instruction drift")
        system = wc.WRITE.replace(_ORIGINAL, _DIRECTIVE, 1)
        request = system, deepcopy(payload), schema
        wire = wc.wire("write", *request)
        if not adapter._fits(prior, "write") or not adapter._fits(wire, "write"):
            return None, dict(status="writer_limit")
        return request, dict(status="ready", writer_sha256=sha256(wire).hexdigest())
    except adapter._INVALID:
        return None, dict(status="invalid_input")
