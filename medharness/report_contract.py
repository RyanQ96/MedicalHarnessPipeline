"""Report-local handoff at the end of late actions. No retrieval, scoring or model calls."""

from collections import defaultdict
from dataclasses import fields
from time import time

from . import evidence_map, full_writer, report_identity, report_scope
from ._writer_contract import require
from .pipeline import Harness, State


def from_trace(trace):
    """Use only State fields, ignoring CLI diagnostics and any unrelated metadata."""
    return State(**{f.name: trace[f.name] for f in fields(State)})


def _index(state):
    # Reuse the actual reader window, source, quote and pre-scope check validation.
    # Do not fold later reconsideration into those earlier result/context roles.
    require(
        not any(event["stage"] == "full_writer" for event in state.events),
        "expected state before full_writer",
    )
    trace = vars(state)
    prefix = evidence_map.build(trace)
    proofs, claims, late = defaultdict(list), defaultdict(list), defaultdict(list)
    for check in prefix["checks"]:
        if check["accepted"] is True:
            path = check["result"] + check["context"]
            proofs[check["text"], tuple(path)].append(check)
    for n, event in enumerate(state.events, 1):
        if event["stage"] == "claim_decision" and event.get("result"):
            claims[evidence_map._signature(event["result"])].append(n)
        if event["stage"] == "reconsider_verdict" and event.get("accept") is True:
            late[evidence_map._signature(event["row"])].append(n)
    return proofs, claims, late


def _row(state, position, finding, card_id, index, requests):
    proofs, claims, late = index
    signature = evidence_map._signature(finding)
    text, path = signature
    sources = [evidence_map._source(vars(state), sid) for sid in path]
    reports = list(dict.fromkeys(s["key"] for s in sources))
    checks = proofs[signature]
    row = dict(
        position=position,
        card_id=card_id,
        reports=reports,
        checks=[c["event"] for c in checks],
        claims=claims[signature],
        late=late[signature],
        result=[],
        context=[],
        links=[],
    )
    if len(reports) != 1:
        return dict(row, kind="cross_report")
    (key,) = reports
    publication = report_identity.publication(state, key)
    require(publication is not None, "missing report key")
    row["publication"] = publication
    if not checks:
        kind = "late_only" if row["late"] else "claim_only" if row["claims"] else "unlinked"
        return dict(row, kind=kind)
    require(all(c["key"] == key for c in checks), "check report drift")
    roles = {(tuple(c["result"]), tuple(c["context"])) for c in checks}
    if len(roles) != 1:
        return dict(row, kind="role_conflict")
    check = checks[0]
    row.update(kind="bound", result=check["result"], context=check["context"])
    # Identity and statistics have different sources. A title is bibliographic only.
    row["stage_hints"] = report_scope.stages(state.docs[key]["title"])
    row["observations"] = report_scope.observations(state.spans, row["result"])
    subjects = {s["text"] for r in requests for s in r["fields"].get("study", [])}
    row["links"] = [
        report_scope.compare(req, row, text, state.spans, subjects=subjects) for req in requests
    ]
    return row


def _assemble(state, requests, payload, excluded):
    index = _index(state)
    requests = report_scope.requirements(state.question, requests)
    # Reconstruct selected addresses only, with the same splitter used on the live path.
    # A well-formed ID alone does not prove the excerpt belongs to this line.
    selected_ids = {sid for finding in state.answer for sid in finding["spans"]}
    keys = {state.spans[sid]["key"] for sid in selected_ids}
    actual = {
        sp["id"]: sp
        for k in keys
        for sp in Harness.spans_of(None, state.docs[k])
        if sp["id"] in selected_ids
    }
    require(all(actual.get(sid) == state.spans[sid] for sid in selected_ids), "stale selected source")
    cards = iter(payload["cards"])
    rows = []
    for i, finding in enumerate(state.answer, 1):
        cid = None if i in excluded else next(cards)["id"]
        rows.append(_row(state, i, finding, cid, index, requests))
    proofs, _, _ = index
    selected = {evidence_map._signature(r) for r in state.answer}
    # Only event IDs, never extra candidate text, enter the audit of unused evidence.
    unused = [c["event"] for sig, group in proofs.items() if sig not in selected for c in group]
    return dict(
        rows=rows,
        requests=requests,
        unselected_checks=sorted(unused),
        question_hints=dict(
            stages=report_scope.stages(state.question), measures=report_scope.measures(state.question)
        ),
    )


def build(state, requests=None):
    """Read a pre-Writer State. IDs in this diagnostic view are canonical span IDs."""
    payload, _, excluded = full_writer.project(state)
    return _assemble(state, requests, payload, excluded)


def project(state, requests=None):
    """Same return contract as full_writer.project. Never expose omitted cards or history."""
    payload, aliases, excluded = full_writer.project(state)
    audit = _assemble(state, requests, payload, excluded)
    ids = {sid: short for short, sid in aliases.items()}
    selected = [row for row in audit["rows"] if row["card_id"]]
    for card, row in zip(payload["cards"], selected, strict=True):
        require(card["id"] == row["card_id"], "card drift")
        side = dict(kind=row["kind"], publication=row["publication"], links=row["links"])
        if row["kind"] == "bound":
            for field in ("result", "context"):
                side[field] = [ids[k] for k in row[field]]
            require(side["result"] + side["context"] == card["source_ids"], "source drift")
            side["stage_hints"] = row["stage_hints"]
            side["observations"] = [dict(obs, source=ids[obs["source"]]) for obs in row["observations"]]
        card["provenance"] = side
    payload["report_contract"] = dict(
        requests=audit["requests"],
        hints=audit["question_hints"],
        rule="Field alignment is not coverage. Never substitute a related "
        "report or measure. Support each side from its own result.",
    )
    return payload, aliases, excluded


def comparison(payload, uses, request_ids):
    """Ordered one-to-one comparison proposal. Preserve each local path before expand()."""
    cards = {card["id"]: card for card in payload["cards"]}
    requested = {r["id"]: r["fields"] for r in payload["report_contract"]["requests"]}
    require(
        len(request_ids) == 2 and len(set(request_ids)) == 2 and set(request_ids) <= requested.keys(),
        "need two distinct known requests",
    )
    require(
        1 <= len(uses) <= 2 and len(set(uses)) == len(uses) and set(uses) <= cards.keys(),
        "invalid card choice",
    )
    sides = []
    for i, request in enumerate(request_ids):
        if i >= len(uses):
            sides.append(dict(request=request, status="unknown", reason="missing_side"))
            continue
        card = cards[uses[i]]
        actual = card["provenance"]
        link = next((x for x in actual["links"] if x["request"] == request), None)
        sides.append(
            dict(
                link or dict(request=request, status="unknown", reason=actual["kind"]),
                card_id=card["id"],
                pmid=actual["publication"]["pmid"],
                result=actual.get("result", []),
                context=actual.get("context", []),
            )
        )
    different_reports = len({s.get("pmid") for s in sides if s.get("pmid")}) == 2
    distinct_requests = requested[request_ids[0]] != requested[request_ids[1]]
    ready = distinct_requests and different_reports and all(s["status"] == "aligned" for s in sides)
    return dict(
        sides=sides, different_reports=different_reports, ready_for_review=ready, relation="unassessed"
    )


def shadow(state):
    """Optional trace only. A corrupt input never changes or removes an existing answer."""
    start = time()
    try:
        contract = build(state)
    except (KeyError, TypeError, AttributeError, ValueError, IndexError) as exc:
        state.log("report_contract", start, error=type(exc).__name__, contract=None)
    else:
        state.log("report_contract", start, error=None, contract=contract)
