"""A-01. Offer intact verified findings to the first B2 write only."""

from types import SimpleNamespace

from . import evidence_map, full_writer, scope_synthesis
from ._writer_contract import require
from .pipeline import Harness

LIMIT = 4


def _vetoes(events, pool_number):
    """Only the two successful decisions in this scope pass count."""
    decisions = {}
    for number, event in enumerate(events[pool_number:], pool_number + 1):
        stage = event["stage"]
        if stage in ("scope_merge", "scope_pool", "scope_review"):
            break
        if stage not in ("scope_revision", "scope_appeal") or event.get("error"):
            continue
        require(stage not in decisions, "ambiguous scope decisions")
        decisions[stage] = dict(
            event=number,
            ids=list(
                dict.fromkeys(
                    v["id"] for v in event["response"].get("violations", []) if v["reason"].strip()
                )
            ),
        )
    revision = decisions.get("scope_revision", {})
    appeal = decisions.get("scope_appeal", {})
    vetoed = [cid for cid in revision.get("ids", []) if cid in appeal.get("ids", [])]
    return decisions, vetoed


def _facets(events, index, audit):
    number = index["stages"]["scope_pool"]
    pool = events[number - 1]
    review = events[number - 2]
    require(
        number >= 2 and review["stage"] == "scope_review" and not review.get("error"),
        "no successful original nomination",
    )
    # Rebuild the raw-to-clean position map, even for truncated or identical part labels.
    raw = review["response"]["facets"]
    clean = [
        (i, kept)
        for i, facet in enumerate(raw[:10], 1)
        for kept in scope_synthesis.clean_facets({"facets": [facet]}, pool["candidates"])
    ]
    require([f for _, f in clean] == pool["facets"], "scope nomination mismatch")
    require(
        isinstance(pool["eligible"], list) and set(pool["eligible"]) <= pool["candidates"].keys(),
        "invalid eligible IDs",
    )
    decisions, vetoed = _vetoes(events, number)
    audit.update(pool_event=number, review_event=number - 1, scope_decisions=decisions, vetoed=vetoed)
    return clean


def _binding(state, index, candidate, detail, reconstructed):
    path = candidate["spans"]
    if not candidate["eligible"]:
        return "ineligible"
    if not path or not candidate["text"].strip() or len(set(path)) != len(path):
        return "invalid_binding"
    keys = {state.spans[sid]["key"] for sid in path}
    if len(keys) != 1:
        return "cross_report"
    (key,) = keys
    checks = [
        e for e in index["checks"] if e["event"] in candidate["report_checks"] and e["accepted"] is True
    ]
    if not checks:
        return "no_atomic_check"
    detail["check_events"] = [e["event"] for e in checks]
    splits = {(tuple(e["result"]), tuple(e["context"])) for e in checks}
    if len(splits) != 1:
        return "role_conflict"
    result, context = splits.pop()
    require(list(result + context) == path and all(e["key"] == key for e in checks), "broken proof")
    reads = index["reports"][key]["reads"]
    detail.update(
        pmid=key,
        result=list(result),
        context=list(context),
        read_events=[
            r["event"]
            for r in reads
            if not r["error"]
            and set(path) <= set(r["sources"])
            and any(
                r["event"] < e["event"]
                and r["stage"] == ("report_read" if e["stage"] == "report_check" else "study_map")
                for e in checks
            )
        ],
    )
    require(detail["read_events"], "no prior window")
    if key not in reconstructed:
        reconstructed[key] = {s["id"]: s for s in Harness.spans_of(None, state.docs[key])}
    if any(reconstructed[key].get(sid) != state.spans[sid] for sid in path):
        return "stale_source"
    return None


def _choose(state, payload, aliases, audit):
    index = evidence_map.build(vars(state))
    if "scope_pool" not in index["stages"]:
        return []
    facets = _facets(state.events, index, audit)
    candidates = index["candidates"]
    originals = {(c["text"], tuple(aliases[i] for i in c["source_ids"])) for c in payload["cards"]}
    signatures, citations = set(originals), {frozenset(path) for _, path in originals}
    base = set(aliases.values())
    order = []
    for i, (raw, facet) in enumerate(facets, 1):
        present = any(evidence_map._signature(candidates[k]) in originals for k in facet["ids"])
        order.append((present, i, raw, facet["ids"]))
    selected, reconstructed = [], {}
    for present, i, raw, ids in sorted(order, key=lambda x: x[0]):
        for cid in ids:
            detail = dict(facet=i, raw_facet=raw, originally_present=present, candidate_id=cid)
            row = candidates[cid]
            sig = evidence_map._signature(row)
            path = frozenset(row["spans"])
            if cid in audit["vetoed"]:
                reason = "scope_veto"
            elif sig in signatures:
                reason = "duplicate_finding"
            elif path in citations:
                reason = "duplicate_citations"
            elif path <= base:
                reason = "no_new_source"
            else:
                reason = _binding(state, index, row, detail, reconstructed)
            if reason:
                audit["skipped"].append(dict(detail, reason=reason))
                continue
            signatures.add(sig)
            citations.add(path)
            selected.append(dict(text=row["text"], spans=list(row["spans"])))
            detail["new_spans"] = [sid for sid in row["spans"] if sid not in base]
            audit["added"].append(detail)
            if len(selected) == LIMIT:
                return selected
            break
    return selected


def project(state):
    """Keep all original aliases. Return program-only audit as a separate fourth value."""
    payload, aliases, excluded = full_writer.project(state)
    audit = dict(added=[], skipped=[], vetoed=[], pool_event=None, review_event=None)
    if not payload["cards"]:
        return payload, aliases, excluded, dict(audit, status="no_single_report")
    try:
        require(not any(e["stage"] == "full_writer" for e in state.events), "expected pre-Writer input")
        selected = _choose(state, payload, aliases, audit)
        if not selected:
            return payload, aliases, excluded, dict(audit, status="unchanged")
        # Project only the additions through the frozen source/address checks. Their
        # temporary IDs never escape. New S IDs follow the original hash order.
        additions, paths, rejected = full_writer.project(
            SimpleNamespace(answer=selected, question=state.question, spans=state.spans, docs=state.docs)
        )
        require(not rejected, "nonlocal addition")
        inverse = {sid: label for label, sid in aliases.items()}
        sources = dict(payload["sources"])
        for temporary, sid in paths.items():
            if sid not in inverse:
                label = f"S{len(inverse)+1}"
                inverse[sid] = label
                sources[label] = additions["sources"][temporary]
        cards = list(payload["cards"])
        for row, detail in zip(selected, audit["added"], strict=True):
            ids = [inverse[sid] for sid in row["spans"]]
            card_id = f"U{len(cards)+1}"
            cards.append(dict(id=card_id, text=row["text"], source_ids=ids))
            detail.update(card_id=card_id, source_ids=ids)
        return (
            dict(payload, cards=cards, sources=sources),
            {v: k for k, v in inverse.items()},
            excluded,
            dict(audit, status="expanded"),
        )
    except (KeyError, AttributeError, TypeError, ValueError, IndexError) as exc:
        # Never send a partial menu if the upstream record cannot be reconstructed.
        return (
            payload,
            aliases,
            excluded,
            dict(audit, added=[], status="invalid_history", error=type(exc).__name__),
        )
