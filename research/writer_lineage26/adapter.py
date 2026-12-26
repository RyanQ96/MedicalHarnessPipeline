"""One pre-Writer snapshot, two native W1 requests. No execution path."""
from dataclasses import dataclass, field
import json
from types import MappingProxyType
from typing import NamedTuple


BASELINE = MappingProxyType(dict(enabled=True, order="uses_first", revision="preserve_explicit",
                                 outcome_map="off", relation_completion=True))

_GUIDE = """

Where present, source_roles gives reading pointers from that card's original check. Recheck the
excerpts yourself. A record_id identifies only the report. Establish study identity separately.
Look to result for the stated finding, which may be a design fact. Use context only for conditions
explicitly linked to that finding, never to supply an effect. Separate observations even within a
card. For each estimate you use, keep the study, arms and reference, population and analysis set,
outcome, counting rule and time window, effect measure, units and uncertainty needed to interpret
it. Omit less relevant details freely. Never transfer qualifiers from another observation or an
omitted statistic. Leave unknowns unstated. The same evidence rules apply to cards without roles."""


@dataclass(frozen=True, slots=True)
class Proof:
    report: str
    stage: str
    read_event: int
    map_event: int
    check_event: int
    result: tuple[str, ...]
    context: tuple[str, ...]
    pick_event: int | None = None
    candidate_id: str | None = None
    map_identity_alias: str | None = None
    trial_identity: str = "unknown"


@dataclass(frozen=True, slots=True)
class Entry:
    card: str
    original_position: int
    proof: Proof | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class Projection:
    inventory: tuple[Entry, ...]
    _native_json: str = field(repr=False)

    @property
    def native(self):
        """A fresh (payload, aliases, excluded) triple in native insertion order."""
        return tuple(json.loads(self._native_json))


class Request(NamedTuple):
    system: str
    data: dict
    schema: dict
    wire: bytes


def _snapshot(native):
    # Unlike the user message on the wire, preserve dictionary order here too.
    return json.dumps(native, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def project(state, *, native=None, option=BASELINE) -> Projection:
    """Replay each native U card. An optional saved triple must match the whole projection."""
    from medharness import full_writer
    from .replay import inventory

    if (not isinstance(option, (dict, MappingProxyType)) or option != BASELINE
            or option["enabled"] is not True or option["relation_completion"] is not True):
        raise ValueError("expected the exact W1 baseline option")
    if type(state.question) is not str or not state.question.strip():
        raise ValueError("missing question")
    current = full_writer.project(state)
    saved = _snapshot(current)
    if native is not None and (native != current or _snapshot(native) != saved):
        raise ValueError("stale native projection")
    return Projection(inventory(state, *current), saved)


def render(view: Projection, *, lineage: bool = False) -> Request | None:
    """Return a detached native request. No single-report card means no W1."""
    from medharness import full_writer
    from medharness import _writer_contract as protocol

    if type(lineage) is not bool:
        raise ValueError("expected boolean lineage switch")
    payload, _, _ = view.native
    if not payload["cards"]:
        return None
    system = full_writer.instruction(BASELINE)
    schema = protocol.schema(payload, "B")
    if lineage and any(item.proof for item in view.inventory):
        system += _GUIDE
        for card, item in zip(payload["cards"], view.inventory, strict=True):
            protocol.require(card["id"] == item.card, "card order")
            proof = item.proof
            if proof is not None:
                protocol.require(list(proof.result + proof.context) == card["source_ids"], "source order")
                card["source_roles"] = dict(via=proof.stage, result=list(proof.result),
                                            context=list(proof.context))
    return Request(system, payload, schema, protocol.wire("write", system, payload, schema))
