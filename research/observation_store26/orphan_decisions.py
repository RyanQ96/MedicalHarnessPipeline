"""S33. One explicit disposition per S32 lead before W1. No dispatch or state writes."""

from copy import deepcopy

from medharness import _writer_contract as wc

from . import adapter, orphan_map
from .adapter import Review
from .orphan_map import Projection

__all__ = ["Review", "Projection", "offer", "translate", "prepare"]

_DISPOSITIONS = ("select", "other_scope", "not_requested", "not_result", "uncertain")

# Keep S32 through the end of its selection rules. Replace only the response paragraph.
_SYSTEM = orphan_map._SYSTEM.rsplit("\n\n", 1)[0] + """

Return JSON with decisions, one entry for every lead ID. Give each a disposition and context.
Use select only for a result meeting the rules above, other_scope for a different study or
scope, not_requested for an outcome not asked for, not_result for a lead that does not report
a result, and uncertain for any ambiguity. All leads may be left unselected. Give [] as
context for every disposition except select.

For each selected lead, give the minimum context needed to identify and interpret that exact
result. Use [] for a self-contained lead. Drop any line whose removal leaves the interpretation
intact. Give each necessary other line's ID and one main role (identity, population, arms,
endpoint, analysis or time). Another lead may supply context. Never repeat a line within an
entry or borrow conditions across results. Include a shared line separately only where
explicitly applicable each time. IDs, dispositions and roles only."""


def _schema(data):
    leads = data["leads"]
    labels = [line["id"] for line in data["lines"]]
    wc.require(type(leads) is list and leads and len(leads) == len(set(leads))
               and len(labels) == len(set(labels)) and set(leads) <= set(labels), "lead labels")
    item = wc.obj(line=adapter._enum(labels), role=adapter._enum(orphan_map._ROLES))
    context = adapter._array(item, len(labels) - 1)
    decisions = {lead: wc.obj(disposition=adapter._enum(_DISPOSITIONS), context=deepcopy(context))
                 for lead in leads}
    return wc.obj(decisions=wc.obj(**decisions))


def _pair(state, native, leads):
    original = orphan_map.offer(state, native, leads)
    if original is None:
        return None, None
    review = Review(_SYSTEM, original.data, _schema(original.data))
    return original, (review if adapter._fits(review.wire, "local") else None)


def offer(state, native, leads) -> Review | None:
    """Return the complete decision request only if both local wires fit."""
    return _pair(state, native, leads)[1]


def translate(review, reply) -> dict:
    """Convert one duplicate-key-checked reply to detached S32 rows in offered lead order."""
    wc.require(type(review) is Review and review.system == _SYSTEM, "decision review")
    # A saved Review contains mutable dictionaries. Never trust a widened enum on replay.
    try:
        schema = _schema(review.data)
    except (KeyError, TypeError) as exc:
        raise ValueError("decision review") from exc
    wc.require(review.schema == schema and adapter._matches(schema, reply), "schema")

    results = []
    for lead in review.data["leads"]:
        decision = reply["decisions"][lead]
        context = decision["context"]
        if decision["disposition"] != "select":
            wc.require(not context, "context on abstention")
            continue
        lines = {item["line"] for item in context}
        wc.require(lead not in lines and len(lines) == len(context), "repeated address")
        results.append(dict(lead=lead, context=deepcopy(context)))
    return dict(results=results)


def prepare(state, native, leads, observation_wire, selection, sent, reply) -> Projection:
    """Authenticate S33 bytes before translation. S32 owns the control, audit and W1."""
    inputs = state, native, leads, observation_wire, selection
    original, review = _pair(state, native, leads)
    if review is None or type(sent) is not bytes or sent != review.wire:
        # Never forward caller bytes here, even if they match the S32 request.
        control = orphan_map.prepare(*inputs, None, None)
        if original is not None and review is None and control.audit["reason"] == "stale_offer":
            # Only the larger decision schema overflowed. Preserve earlier S32 failures.
            return control._replace(audit=dict(control.audit, reason="review_budget"))
        return control

    try:
        translated = translate(review, reply)
    except ValueError:
        translated = None  # S32 rejects the whole reply, distinct from valid abstention.
    return orphan_map.prepare(*inputs, original.wire, translated)
