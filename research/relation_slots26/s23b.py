"""Opt-in fixed-W2 review with per-card replay. No saved proofs or execution hooks."""
from dataclasses import asdict
from hashlib import sha256
import re

from medharness import _writer_contract as p, full_writer, registry
from research import writer_lineage26
from research.writer_lineage26.adapter import _snapshot
from research.relation_slots26 import adapter
from research.relation_slots26.adapter import (
    Review, _choices, _enum, _observations, _schema, _select, _slots, _valid, _words,
)


_INVALID = adapter._INVALID + (ArithmeticError, RecursionError)
_DIFFERENT = ("different_population", "different_arms", "different_endpoint",
              "different_time", "different_analysis")
_GUIDE = """

For this review every slot is confined to one used card. Read cards as ordered address lists.
A line can be context on one card and result on another. Use it only in the role shown for
this observation. Do not combine cards even when a result is repeated. Use the entire ordered
result group only if every line is indispensable. If the group mixes observations, abstain.
For identity copy the shortest distinguishing name, registration or explicit recruitment
detail verbatim from the study line into identity. For recruitment also quote the surrounding
clause explicitly stating recruitment from that cohort, site or enrollment period in recruitment.
Otherwise leave recruitment empty. Generic eligibility or assignment, sample sizes, outcomes,
different reports or titles alone cannot establish recruitment. Never infer identity from order.

Before choosing sides, independently account for EVERY card in cards once in coverage, even
if it has no selectable slot. Assess scope from the actual assertion in the whole draft.
Count every qualifying observation, even contrary or null results. For all, include every
observation as required and give a result line as source. For scoped, copy the shortest explicit
condition shared by the target and every selected side into restriction. Use matches_scope with
the cited line showing this condition. Omit only cards explicitly outside that condition.
Give their own source and quote the conflicting condition verbatim in detail. Direction or
significance never defines scope. For named, include each study explicitly identified in the
target as named_here with its study line as source. For outside_named give the other study's
distinguishing identity verbatim in detail and its own source.
Never use named to narrow a generalization or omit a named study. Leave detail empty for
inclusions and context_only. Leave restriction empty except for scoped. A card supplying only context
already cited in this position may be context_only with the exact role source.
Check the final sides against this inventory. Require one side per included card, no others.
If scope, independence or any classification is unclear, abstain with scope unclear, empty
restriction and empty coverage. The case digest is for drift detection only."""


def _contract(choices, slots, cards):
    base = _schema(choices, slots)["properties"]
    side = base["sides"]["items"]["properties"]
    quote = dict(type="string", maxLength=240)
    base["sides"]["items"] = p.obj(**side, identity=quote, recruitment=quote)
    audit = p.obj(card=_enum(*cards),
                  disposition=_enum("required", "matches_scope", "named_here", "context_only",
                                    "outside_named", *_DIFFERENT, "unclear"),
                  source=_enum(*sorted({s for path in cards.values() for s in path}), "unknown"),
                  detail=quote)
    return p.obj(scope=_enum("all", "scoped", "named", "unclear"),
                 restriction=quote,
                 coverage=dict(type="array", maxItems=len(cards), items=audit), **base)


def _valid_reply(spec, value):
    """Extend S23's closed schema forms with bounded verbatim quotations."""
    if spec["type"] == "object":
        fields = spec["properties"]
        return (type(value) is dict and fields.keys() == value.keys()
                and all(_valid_reply(s, value[k]) for k, s in fields.items()))
    if spec["type"] == "array":
        return (type(value) is list and spec.get("minItems", 0) <= len(value) <= spec["maxItems"]
                and all(_valid_reply(spec["items"], v) for v in value))
    if "maxLength" in spec:
        return type(value) is str and len(value) <= spec["maxLength"]
    return _valid(spec, value)


def _checked(view, payload, draft, eligible):
    """The inventory is freshly replayed, never supplied by the caller or reviewer."""
    slots, trace = [], []
    for entry, card in zip(view.inventory, payload["cards"], strict=True):
        proof = entry.proof
        origins = [i for i, row in draft.items() if entry.card in row["uses"]]
        if not origins or proof is None or proof.report not in eligible:
            continue
        p.require(entry.card == card["id"] and list(proof.result + proof.context) == card["source_ids"],
                  "card drift")
        if not all(payload["sources"][s]["view"] in ("abstract", "fulltext") for s in proof.result):
            continue
        trace.append(asdict(entry))
        slots.append(dict(report=proof.report, cards=[entry.card], positions=origins,
                          results=list(proof.result), context=list(proof.context), requests=[]))
    return slots, trace


def _combine(state, payload, aliases, draft, cards, checked):
    old, conflicts = _slots(state, payload, aliases, draft)
    protected = {s for o in checked for s in o["results"] + o["context"]}
    # Never retain a looser alternative for a replayed result, or let an
    # attached context line escape via a map or question link as a result.
    # Keep an ordinary path intact only when the card has one unambiguous slot.
    # The coverage inventory counts cards, so two alternative observations on
    # one unchecked card must never be collapsed into a single required side.
    ordinary = {}
    for o in old.values():
        if len(o["cards"]) != 1 or not o["positions"] or protected.intersection(o["results"]):
            continue
        uid, = o["cards"]
        if set(o["results"] + o["context"]) <= set(cards[uid]):
            ordinary[uid] = None if uid in ordinary else o
    slots = checked + [o for o in ordinary.values() if o is not None]

    question = _words(payload["question"])

    def relevance(o):
        text = " ".join(payload["sources"][s]["text"] for s in o["results"] + o["context"])
        return bool(o["requests"]), len(question & _words(text))

    ranked = sorted(slots, key=relevance, reverse=True)
    return {f"O{i}": o for i, o in enumerate(ranked, 1)}, conflicts


def _has_checks(state):
    for e in state.events:
        stage = e["stage"]
        if (stage in ("scope_review", "scope_pool", "scope_pick", "scope_merge")
                or stage.startswith("full_writer")):
            break
        if (stage in ("study_check", "report_check") and e.get("accepted") is True
                and e.get("candidate") in state.answer):
            return True
    return False


def _build(state, native, uses, rows):
    p.require(type(native) is tuple and len(native) == 3, "expected native triple")
    payload, aliases, _ = native
    if not _has_checks(state):
        # Avoid importing the native reader and its optional index on plain S23 histories.
        current = full_writer.project(state)
        p.require(current == native and _snapshot(current) == _snapshot(native), "stale native")
        return adapter.offer(state, payload, aliases, uses, rows)
    view = writer_lineage26.project(state, native=native)
    p.require(type(uses) is list and type(rows) is list and 1 <= len(rows) <= 10
              and all(type(u) is list for u in uses), "invalid draft")
    sentences = [dict(text=r["text"], uses=u) for r, u in zip(rows, uses, strict=True)]
    p.require(full_writer.expand(payload, dict(sentences=sentences)) == rows, "W1 expansion")
    draft = {f"P{i}": dict(text=r["text"], source_ids=list(r["source_ids"]), uses=list(u))
             for i, (r, u) in enumerate(zip(rows, uses), 1)}
    eligible, _ = _observations(state, aliases)
    checked, trace = _checked(view, payload, draft, eligible)
    if not checked:
        return adapter.offer(state, payload, aliases, uses, rows)

    used = {uid for u in uses for uid in u}
    cards = {c["id"]: list(c["source_ids"]) for c in payload["cards"] if c["id"] in used}
    slots, conflicts = _combine(state, payload, aliases, draft, cards, checked)
    needed = {s for path in cards.values() for s in path}
    sources = {s: dict(report=state.spans[aliases[s]]["key"], view=x["view"], text=x["text"])
               for s, x in payload["sources"].items() if s in needed}
    choices = _choices(draft, sources, slots, conflicts)
    if not choices:
        return None
    reports = {x["report"]: dict(title=payload["sources"][s]["title"], year=payload["sources"][s]["year"])
               for s, x in sources.items()}
    data = dict(question=payload["question"], draft=[dict(position=i, **r) for i, r in draft.items()],
                choices=choices, slots=slots, reports=reports, sources=sources, cards=cards,
                incompatible=[pair for pair in conflicts if set(pair) <= reports.keys()],
                case=sha256(p.line([native, trace]).encode()).hexdigest())
    if len(needed) > 64 or len(slots) > 64 or len(p.line(data).encode()) > 64000:
        return None
    return Review(adapter.SYSTEM + _GUIDE, data, _contract(choices, slots, cards))


def offer(state, native, uses, rows):
    """Pass the complete native W1 triple, exact uses and plain fixed W2 rows."""
    try:
        return _build(state, native, uses, rows)
    except _INVALID:
        return None
    except ModuleNotFoundError as exc:
        if exc.name != "tantivy":
            raise
        return None  # Cannot replay a possible check without the native reader.


def _quote(text, value):
    return (type(value) is str and 2 <= len(value) <= 240 and value.strip() == value
            and value.casefold() != "unknown" and any(c.isalpha() for c in value)
            and re.search(r"(?<![\w-])" + re.escape(value) + r"(?![\w-])", text) is not None)


def _mentions(text, value):
    return _quote(text.casefold(), value.casefold())


def _identity(data, side):
    source = data["sources"][side["study"]]
    value = side["identity"]
    p.require(_quote(source["text"], value), "missing local identity")
    clause = side["recruitment"]
    if side["basis"] == "recruitment":
        p.require(source["view"] != "title" and _quote(source["text"], clause) and _quote(clause, value)
                  and any(w.isalpha() for w in _words(clause) - _words(value)), "no recruitment clause")
    else:
        p.require(not clause, "unexpected recruitment")
        if side["basis"] == "registration":
            p.require(registry._CODE.fullmatch(value), "registration mismatch")
    return "".join(c for c in value.casefold() if c.isalnum())


def _coverage(data, reply):
    scope, restriction = reply["scope"], reply["restriction"]
    row = next(r for r in data["draft"] if r["position"] == reply["position"])
    text = row["text"]
    p.require(scope != "unclear" and (_quote(text, restriction) if scope == "scoped"
                                     else restriction == ""), "unresolved scope")
    required, identities, context, excerpts = {}, set(), set(), {}
    for side in reply["sides"]:
        slot = data["slots"][side["slot"]]
        uid, = slot["cards"]
        p.require(side["results"] == slot["results"], "partial or reordered result")
        identity = _identity(data, side)
        p.require(identity not in identities, "repeated study identity")
        identities.add(identity)
        roles = {side[r] for r in adapter._ROLES}
        cited = sorted(roles.union(side["results"]))
        excerpts[uid] = " ".join(data["sources"][s]["text"] for s in cited)
        required[uid] = side
        context.update(set(slot["context"]) & roles)

    for uid, side in required.items():
        p.require(not any(_mentions(x, side["identity"]) for other, x in excerpts.items() if other != uid),
                  "shared identity")
    named = {uid for uid, side in required.items() if _mentions(text, side["identity"])}
    if named or scope == "named":
        p.require(named == required.keys(), "ambiguous named set")
    _inventory(data, reply, row, required, context, excerpts)


def _inventory(data, reply, row, required, context, excerpts):
    scope, restriction = reply["scope"], reply["restriction"]
    # A longer exclusion quote must not hide a distinctive name present in the claim.
    unexplained = _words(row["text"]) - _words(" ".join(excerpts.values()))
    seen, selected = set(), set()
    for item in reply["coverage"]:
        uid, why, source, detail = (item[k] for k in ("card", "disposition", "source", "detail"))
        path = data["cards"][uid]
        p.require(uid not in seen and source in path, "invalid coverage witness")
        seen.add(uid)
        evidence = data["sources"][source]
        if why in ("required", "matches_scope", "named_here"):
            side = required[uid]
            p.require(not detail, "unexpected exclusion")
            if why == "required":
                p.require(scope == "all" and source in side["results"], "wrong observation")
            elif why == "named_here":
                p.require(scope == "named" and source == side["study"], "wrong identity")
            else:
                cited = side["results"] + [side[r] for r in adapter._ROLES]
                p.require(scope == "scoped" and source in cited and evidence["view"] != "title"
                          and _mentions(evidence["text"], restriction), "unlocated restriction")
            selected.add(uid)
        elif why == "context_only":
            p.require(not detail and uid in row["uses"] and set(path) <= context
                      and not any(uid in o["cards"] for o in data["slots"].values()), "not context only")
        else:
            p.require(uid not in row["uses"] and _quote(evidence["text"], detail)
                      and not _mentions(row["text"], detail)
                      and not any(_mentions(x, detail) for x in excerpts.values()), "unresolved exclusion")
            if why == "outside_named":
                p.require(scope == "named" and not any(_words(data["sources"][s]["text"]) & unexplained
                                                       for s in path), "possibly named study")
            else:
                p.require(scope == "scoped" and why in _DIFFERENT and evidence["view"] != "title"
                          and not any(_mentions(data["sources"][s]["text"], restriction) for s in path),
                          "unresolved restriction")
    p.require(seen == data["cards"].keys() and selected == required.keys(), "incomplete coverage")


def validate(state, native, uses, rows, sent, reply):
    """Rebuild from original inputs, then enforce S23 and the independent coverage inventory."""
    def unchanged(reason):
        return dict(status="no_op", reason=reason, rows=rows, added=[])

    review = offer(state, native, uses, rows)
    if review is None or type(sent) is not bytes or sent != review.wire:
        return unchanged("unavailable_or_stale")
    if "case" not in review.data:
        return adapter.validate(state, *native[:2], uses, rows, sent, reply)
    try:
        if not _valid_reply(review.schema, reply):
            return unchanged("invalid_reply")
        if reply["relation"] == "abstain":
            p.require(reply["position"] == "none" and reply["scope"] == "unclear"
                      and not any(reply[k] for k in ("complete", "comparable", "independent", "sides",
                                                    "coverage", "restriction")), "invalid abstention")
            return unchanged("abstain")
        added = _select(review.data, reply)
        _coverage(review.data, reply)
    except _INVALID:
        return unchanged("unsupported_selection")
    if not added:
        return unchanged("unchanged")
    i = int(reply["position"][1:]) - 1
    candidate = list(rows)
    candidate[i] = dict(rows[i], source_ids=rows[i]["source_ids"] + added)
    return dict(status="proposed", position=i + 1, rows=candidate, added=added,
                requires=["static", "local", "whole"])
