"""A-01.2. Repair at most one rejected binding without changing any prose."""

from http.client import HTTPException

from jsonschema import Draft202012Validator

from . import _writer_contract as protocol, evidence_map, evidence_menu, full_writer
from ._writer_contract import require

_INVALID = (LookupError, TypeError, ValueError, AttributeError, ArithmeticError)
_RETAIN = {"accept", "recite", "identity", "narrow"}


def _claim_path(events, row):
    """A retained citation path is evidence of use only. Require pre-pool, ordered provenance."""
    if len(row["claim_decisions"]) != 1:
        return None
    (proof,) = row["claim_decisions"]
    sid, number = proof["id"], proof["event"]
    decision = events[number - 1]
    if not sid or decision.get("error") or decision.get("action") not in _RETAIN:
        return None
    # Readback can test multiple articles before choosing the shortest supported path.
    # Disallow a second decision for this ID or a later check of this same candidate.
    checks = []
    for i, event in enumerate(events, 1):
        if event["stage"] == "scope_pool":
            break
        if event.get("sentence_id") != sid:
            continue
        if event["stage"] == "claim_decision" and i != number:
            return None
        if event["stage"] == "check_sentence" and event.get("candidate") == decision["result"]:
            if i >= number or event.get("error") or event.get("verdict", {}).get("status") != "supported":
                return None
            checks.append((i, event))
    if len(checks) != 1:
        return None
    ((i, event),) = checks
    return dict(
        kind="claim_path",
        sentence_id=sid,
        check_event=i,
        decision_event=number,
        action=decision["action"],
        flags=event["verdict"].get("flags", []),
    )


def _old_card(state, index, audit, signature, new):
    """Match one unambiguous old card, independently of its position in the menu."""
    matches = [
        (cid, r) for cid, r in index["candidates"].items() if evidence_map._signature(r) == signature
    ]
    if len(matches) != 1:
        return None
    cid, row = matches[0]
    if cid in audit["vetoed"] or not row["eligible"]:
        return None
    proof = {}
    failure = evidence_menu._binding(state, index, row, proof, {})
    if failure is None:
        if proof["result"] != new["result"] or proof["pmid"] != new["pmid"]:
            return None
        return dict(proof, kind="atomic", candidate_id=cid)
    if failure != "no_atomic_check" or len(new["result"]) != 1 or row["spans"] != new["result"]:
        return None
    # A path with incompatible role assignments cannot confer result identity.
    if any(
        c["accepted"] and c["key"] == new["pmid"] and set(row["spans"]) & set(c["context"])
        for c in index["checks"]
    ):
        return None
    claim = _claim_path(state.events, row)
    return dict(claim, candidate_id=cid) if claim else None


def _proposal(state, index, audit, cards, row, uses, new):
    # The new menu already validated its entire ordered path against reconstructed
    # article lines. Require every replaced path, including claim-only, to lie on it.
    if any(state.events[i - 1].get("flags") != [] for i in new["check_events"]):
        return "missing_clean_check"
    path = new["result"] + new["context"]
    if not set(row["spans"]) < set(path):
        return "not_strict_superset"
    if not any(state.spans[s]["view"] != "title" for s in new["new_spans"]):
        return "no_new_excerpt"
    old = []
    for uid in uses:
        proof = _old_card(state, index, audit, cards[uid], new)
        if not proof:
            return "unresolved_old_card"
        old.append(dict(proof, card_id=uid))
    # Multiple redundant cards must share one nomination with the new card.
    required = {new["candidate_id"], *(x["candidate_id"] for x in old)}
    common = [
        j
        for j, f in enumerate(state.events[audit["pool_event"] - 1]["facets"], 1)
        if required <= set(f["ids"])
    ]
    if not common:
        return "no_shared_facet"
    return dict(
        old=old,
        new=new,
        shared_facets=common,
        shared_raw_facets=[index["raw_positions"][f - 1] for f in common],
        old_spans=row["spans"],
        new_spans=path,
    )


def _check_baseline(state, base, local_vote):
    """Require successful B2 plus its actual local ballot, never infer a negative from absence."""
    require(
        base["order"] == "uses_first"
        and base["revision"] == "complete_comparisons"
        and base["fallback"] is False
        and base["reason"] == "delivered"
        and base["status"] == "global_checked"
        and base["attempts"] == 4
        and "evidence_menu" not in base
        and "rebind" not in base,
        "expected completed B2",
    )
    payload, aliases, excluded = full_writer.project(state)
    require(
        base["original"] == state.answer
        and base["prior_evidence"] == state.evidence
        and base["aliases"] == aliases
        and base["excluded_positions"] == excluded,
        "wrong checkpoint",
    )
    candidate = base["candidate"]
    require(1 <= len(candidate) <= 10, "bad candidate size")
    draft = [dict(text=r["text"], uses=u) for r, u in zip(candidate, base["uses"], strict=True)]
    expanded = full_writer.expand(payload, dict(sentences=draft))
    flags = []
    for before, after, row in zip(base["first_draft"], candidate, expanded, strict=True):
        require(after["spans"] == before["spans"] == [aliases[s] for s in row["source_ids"]], "path drift")
        flags.append(protocol.issues(row, payload["sources"]))
    require(flags == base["flags"], "flag drift")
    require(
        Draft202012Validator(protocol.LOCAL).is_valid(local_vote)
        and all(type(v["index"]) is int for v in local_vote["sentences"]),
        "bad local ballot",
    )
    cases = [dict(index=i) for i, f in enumerate(flags, 1) if not f]
    kept, status = protocol.local_keep(cases, local_vote)
    final = base["final_indices"]
    require(
        status == "local_checked"
        and kept == base["kept"]
        and final
        and all(type(i) is int for i in base["kept"] + final)
        and final == sorted(set(final) & set(kept))
        and base["admitted"] == [candidate[i - 1] for i in final],
        "unresolved B2",
    )
    return payload, expanded


def _numbers_located(row, sources, new):
    # Match the frozen lexical test, but newly required numbers must occur in
    # actual additional excerpts, not just the title or publication metadata.
    support = " ".join(
        str(sources[s][k] or "") for s in row["source_ids"] for k in ("title", "year", "text")
    )
    missing = protocol.numbers(row["text"]) - protocol.numbers(support)
    added = " ".join(
        sources[s]["text"]
        for s in new["source_ids"]
        if s not in row["source_ids"] and sources[s]["view"] != "title"
    )
    return missing <= protocol.numbers(added)


def _plan(state, base, local_vote):
    payload, rows = _check_baseline(state, base, local_vote)
    triggers = {v["index"]: "local_false" for v in local_vote["sentences"] if v["supported"] is False}
    triggers.update(
        {i: "unlocated_number" for i, f in enumerate(base["flags"], 1) if f == ["unlocated_number"]}
    )
    if not triggers:
        return dict(status="no_trigger")
    menu, aliases, _, audit = evidence_menu.project(state)
    report = dict(
        triggers=[dict(position=i, trigger=t) for i, t in sorted(triggers.items())],
        menu=audit,
        options=[],
        skipped=[],
    )
    if not audit["added"]:
        return dict(report, status="no_new_card")
    index = evidence_map.build(vars(state))
    index["raw_positions"] = [i for i, _ in evidence_menu._facets(state.events, index, {})]
    cards = {c["id"]: (c["text"], tuple(aliases[a] for a in c["source_ids"])) for c in payload["cards"]}
    for i, trigger in sorted(triggers.items()):
        for new in audit["added"]:
            option = _proposal(
                state, index, audit, cards, base["candidate"][i - 1], base["uses"][i - 1], new
            )
            if isinstance(option, dict):
                replacement = dict(text=rows[i - 1]["text"], source_ids=new["source_ids"])
                if protocol.issues(replacement, menu["sources"]) or not _numbers_located(
                    rows[i - 1], menu["sources"], new
                ):
                    option = "deterministic_failure"
            if isinstance(option, str):
                report["skipped"].append(dict(position=i, card_id=new["card_id"], reason=option))
            else:
                report["options"].append(dict(option, position=i, trigger=trigger))
    count = len(report["options"])
    return dict(report, status="proposed" if count == 1 else "ambiguous" if count else "no_match")


def plan(state, outcome, local_vote):
    """Pure audit of a pre-Writer state, exact B2 summary and corresponding local reply value."""
    try:
        return _plan(state, outcome, local_vote)
    except _INVALID as exc:
        return dict(status="invalid_history", error=type(exc).__name__)


def _check(proposal, state, base, ask, audit):
    pos = proposal["position"]
    menu, aliases, _, menu_audit = evidence_menu.project(state)
    require(menu_audit == audit["plan"]["menu"], "changed menu")
    candidate = list(base["candidate"])
    candidate[pos - 1] = dict(text=candidate[pos - 1]["text"], spans=proposal["new_spans"])
    uses = list(base["uses"])
    uses[pos - 1] = [proposal["new"]["card_id"]]
    draft = [dict(text=r["text"], uses=u) for r, u in zip(candidate, uses, strict=True)]
    rows = full_writer.expand(menu, dict(sentences=draft))
    indices = sorted([*base["final_indices"], pos])
    cases = []
    for i in indices:
        row = rows[i - 1]
        require(
            [aliases[k] for k in row["source_ids"]] == candidate[i - 1]["spans"]
            and not protocol.issues(row, menu["sources"]),
            "invalid binding",
        )
        cases.append(
            dict(index=i, text=row["text"], excerpts={s: menu["sources"][s] for s in row["source_ids"]})
        )
    case = cases[indices.index(pos)]
    audit.update(status="local_error", indices=indices)
    local = ask("rebind_local", protocol.ATOM, dict(cases=[case]), protocol.LOCAL)
    audit["local"] = local
    if any(type(v["index"]) is not int for v in local["sentences"]) or protocol.local_keep(
        [case], local
    ) != ([pos], "local_checked"):
        audit["status"] = "local_rejected"
        return None
    audit["status"] = "whole_error"
    whole = ask(
        "rebind_whole", protocol.WHOLE, dict(question=state.question, answer=cases), protocol.GLOBAL
    )
    audit["whole"] = whole
    if protocol.global_keep(indices, whole) != (indices, "global_checked"):
        audit["status"] = "whole_rejected"
        return None
    flags = list(base["flags"])
    flags[pos - 1] = []
    return dict(
        aliases=aliases,
        uses=uses,
        candidate=candidate,
        flags=flags,
        kept=sorted([*base["kept"], pos]),
        final_indices=indices,
        admitted=[candidate[i - 1] for i in indices],
    )


def attempt(state, summary, local_vote, ask):
    """Called only after B2 delivery. Never mutate its original lists or discard it on failure."""
    from dataclasses import replace

    base = dict(summary)
    audit = dict(baseline=base, local_vote=local_vote, status="plan_error", attempts=0)
    summary["rebind"] = audit
    try:
        before = replace(state, answer=base["original"], evidence=base["prior_evidence"])
        decision = plan(before, base, local_vote)
        audit.update(plan=decision, status=decision["status"])
        if decision["status"] != "proposed":
            return
        update = _check(decision["options"][0], before, base, ask, audit)
        if update is None:
            return
        delivered = update["admitted"]
        evidence = list(dict.fromkeys(state.evidence + [s for r in delivered for s in r["spans"]]))
        summary.update(update)
        state.answer, state.evidence = delivered, evidence
        audit["status"] = "delivered"
    except _INVALID + (OSError, HTTPException, RuntimeError, ImportError) as exc:
        audit["error"] = type(exc).__name__
    finally:
        audit["attempts"] = summary["attempts"] - base["attempts"]
