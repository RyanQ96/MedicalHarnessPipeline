"""Read-only validation and reconstruction of the pre-scope projection."""
import json

from medharness import question_scope, scope_synthesis as scope, study_binding
from medharness.pipeline import Harness, State


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode()


def _ids(ids, allowed):
    return (isinstance(ids, list) and all(isinstance(i, str) and i in allowed for i in ids)
            and len(ids) == len(set(ids)))


# Projected structural history only. In particular, no scope replies, free-form
# explanations, raw model output or verifier votes other than the support bit.
_COMMON = {"stage", "error", "response", "seconds", "usage"}
_CHECK = {"key", "candidate", "accepted", "result_ids", "context_ids", "flags"}
_MERGE = {"answer", "options", "selected"}
_FIELDS = {
    "report_read": {"key", "sources"},
    "report_check": _CHECK,
    "report_merge": _MERGE | {"papers", "fallback"},
    "study_map": {"key", "sources", "name", "edges", "registrations", "findings"},
    "study_check": _CHECK | {"candidate_id", "repair", "orientation", "orientation_span"},
    "study_merge": _MERGE | {"step"},
    "study_pick": {"selected"},
    "scope_selection": {"papers", "before", "added", "removed", "candidates", "facet_coverage"},
}


def _window(s, event):
    key, sources = event.get("key"), event.get("sources")
    _require(key in s.docs and sources and _ids(sources, s.spans)
             and all(s.spans[i]["key"] == key for i in sources), "invalid source window")
    if event["stage"] != "study_map":
        return

    def roles(edges):
        return (isinstance(edges, dict) and edges.keys() <= {"identity", *study_binding._ROLES}
                and all(_ids(ids, sources) for ids in edges.values()))

    codes = event.get("registrations", {})
    findings = event.get("findings", [])
    _require(isinstance(event.get("name", ""), str) and roles(event.get("edges", {}))
             and isinstance(codes, dict) and all(isinstance(ids, list) and all(i in sources for i in ids)
                                                for ids in codes.values())
             and isinstance(findings, list), "invalid study map")
    for row in findings:
        _require(isinstance(row, dict) and set(row) <= {"text", "result", "context", "bindings"}
                 and isinstance(row.get("text"), str) and row.get("result") and _ids(row["result"], sources)
                 and _ids(row.get("context"), sources) and roles(row.get("bindings", {})),
                 "invalid mapped finding")


def _history_fields(e, stage):
    _require(stage in _FIELDS and e.keys() <= _FIELDS[stage] | _COMMON
             and (e.get("response") is None or isinstance(e["response"], dict))
             and e.get("error") in (None, False, True, "incomplete")
             and isinstance(e.get("seconds", 0), (int, float)), "unexpected history field")
    for field in ("papers", "before", "added", "removed", "selected", "flags"):
        if field in e:
            _require(isinstance(e[field], list) and all(isinstance(i, str) for i in e[field]),
                     "invalid history list")
    usage = e.get("usage")
    _require(usage is None or (isinstance(usage, dict) and usage.keys() <= {
        "model", "prompt", "completion", "seconds", "finish", "error"}
        and all(isinstance(v, (str, int, float, type(None))) for v in usage.values())),
        "unexpected usage field")
    for field in ("step", "candidate_id", "orientation", "orientation_span"):
        if field in e:
            _require(isinstance(e[field], str), "invalid history label")
    for field in ("fallback", "repair"):
        if field in e:
            _require(type(e[field]) is bool, "invalid history flag")


def validate_unedited(case):
    """Validate the unedited projection before reconstructing any requests."""
    s = case.state
    _require(isinstance(s, State) and isinstance(s.qid, str) and s.qid.strip()
             and isinstance(s.question, str) and s.question.strip() and isinstance(s.docs, dict)
             and isinstance(s.spans, dict) and isinstance(s.events, list) and isinstance(s.answer, list)
             and _ids(s.evidence, s.spans) and isinstance(case.candidates, dict), "invalid original state")

    def card(row):
        _require(isinstance(row, dict) and set(row) == {"text", "spans"}
                 and isinstance(row["text"], str) and row["text"].strip()
                 and row["spans"] and _ids(row["spans"], s.spans), "invalid original card")
        return row["spans"]

    evidence = set(s.evidence)
    for row in s.answer:
        _require(set(card(row)) <= evidence, "missing answer evidence")
    # Review does not serialize the paths. Check even the cards outside the
    # appeal against original sentence addresses, without re-reading a report.
    lines = {}
    for row in case.candidates.values():
        for sid in card(row):
            sp = s.spans[sid]
            key = sp.get("key")
            _require(key in s.docs, "missing original report")
            if key not in lines:
                doc = s.docs[key]
                _require(doc.get("key") == key, "invalid report key")
                lines[key] = {a["id"]: a for a in Harness.spans_of(None, doc)}
            _require(lines[key].get(sid) == sp, "stale original citation")

    last = None
    for e in s.events:
        _require(isinstance(e, dict) and isinstance(e.get("stage"), str), "invalid history event")
        stage = e["stage"]
        _history_fields(e, stage)
        if stage in ("report_merge", "study_merge"):
            last = e.get("answer")
            _require(isinstance(last, list) and isinstance(e.get("options", {}), dict), "invalid merge")
            for row in [*last, *e.get("options", {}).values()]:
                card(row)
        elif stage in ("report_check", "study_check"):
            path = card(e.get("candidate"))
            _require(type(e.get("accepted")) is bool and scope.keys(s, e["candidate"]) == [e.get("key")]
                     and not (e["accepted"] and (e.get("error") or e.get("flags"))), "invalid check")
            if "result_ids" in e:
                result = e["result_ids"]
                _require(result and result == path[:len(result)]
                         and e.get("context_ids", path[len(result):]) == path[len(result):], "invalid check path")
        elif stage in ("study_map", "report_read"):
            _window(s, e)
        elif stage == "scope_selection":
            _require(e.get("papers") == case.papers and type(e.get("candidates", 0)) is int
                     and all(type(n) in (int, float) for n in e.get("facet_coverage", [])),
                     "invalid original selection")
    _require(last is None or _bytes(last) == _bytes(s.answer), "pre-scope answer drift")


def review_inputs(case):
    """Rebuild the native review arguments without invoking any prefix stages."""
    cfg, s = case.cfg, case.state
    _require(cfg["scope_synthesis"]["view"] == "G" and cfg["reconsider"]["mode"] == "check"
             and cfg["reconsider"]["confirm"] is True and cfg["full_writer"]["enabled"] is True
             and cfg["full_writer"].get("outcome_map", "off") == "off", "wrong suffix settings")
    _require(_ids(case.papers, s.docs), "invalid papers")

    def structural(event):
        # The original registration_carry._checked_suffix requires this
        # historic bit in addition to accepted. Never import a rationale,
        # decision on a changed row, or a vote for any new request.
        if not event.get("response"):
            return True
        flag = event["response"]
        return (event["stage"] == "study_check" and isinstance(flag, dict)
                and set(flag) == {"supported"} and type(flag["supported"]) is bool
                and (event.get("accepted") is not True or flag["supported"]))

    _require(all(e["stage"] in _FIELDS and structural(e) for e in s.events),
             "expected structural prefix only")
    constraint = question_scope.years(s.question)
    candidates = scope.eligible_candidates(s, constraint.accepts)
    _require(_bytes(candidates) == _bytes(case.candidates), "frozen pool drift")
    nodes = {e["key"]: e for e in s.events if e["stage"] == "study_map"}
    # scope.prepare tail only. Its prefix would read papers and run more checks.
    info = {key: scope.metadata(s, key, nodes) for r in candidates.values() for key in scope.keys(s, r)}
    options = {i: dict(finding=r["text"], reports=scope.keys(s, r)) for i, r in candidates.items()}
    data = dict(question=s.question, reports=info, options=options)
    args = (scope._SCOPE, data, scope._SCOPE_SCHEMA, 1050)
    return args, candidates, nodes, constraint
