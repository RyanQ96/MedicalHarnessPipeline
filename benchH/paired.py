"""Conditional, in-memory P1 Writer adapter. The caller supplies all science and I/O."""
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import re
import sys
from types import ModuleType, SimpleNamespace

CONTROL = "105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d"
OPTIONS = ("pair_structure@a3c164e",)
STEPS = ("write", "complete", "local", "whole")
ROLES = ("write", "write", "local", "whole")
CAPS = (2048, 2048, 3072, 3072)
MODELS = ("Qwen/Qwen3.5-35B-A3B", "openai/gpt-oss-20b")


@dataclass(frozen=True, slots=True)
class Release:
    qid: str
    control_commit: str
    pre_state_sha256: str
    dependency_sha256: str
    cfg_sha256: str
    control_w1_sha256: str | None


@dataclass(frozen=True, slots=True)
class Result:
    summary: dict
    answer_bytes: bytes | None
    trace: dict | None
    attempts: tuple[dict, ...]


class Abort(RuntimeError):
    """Terminal. Never use a failed result for a retry or an answer."""

    def __init__(self, label, attempts):
        super().__init__(label)
        self.attempts = tuple(row.copy() for row in attempts)


class _Invalid(ValueError):
    pass


def _check(ok, label):
    if not ok:
        raise _Invalid(label)


def _sha(raw):
    return sha256(raw).hexdigest()


def _encode(value, *, sort=False):
    return json.dumps(value, sort_keys=sort, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def digest(value):
    """Canonical JSON pin. Native request and JSONL pins use the actual bytes."""
    return _sha(_encode(value, sort=True))


def _copy(value):
    # Also detach shared list/dict identities. Preserve draft field order.
    return json.loads(_encode(value))


_PRIVATE = re.compile(r'</?think|</?analysis|<\||<¦|reasoning_content|"reasoning"\s*:', re.I)
_FORBIDDEN = re.compile(
    r"(?:^|_)(?:votes?|requests?|receipts?|repl(?:y|ies)|raw|messages?|reasoning|private|"
    r"downstream|judge|gold|evaluation|admitted|residual_safe|final_indices|first_draft|"
    r"full_writer|writer_output|answer_bytes|response_str|transport|local|whole|export|"
    r"verbatim_issues|choices|tool_calls|residual|completion_vote|reasoning_content)(?:_|$)", re.I)


def _plain(x, *, zone=None):
    """Literal JSON only. No coercing keys, tuple/list substitution or user hooks."""
    if type(x) is dict:
        for key, value in x.items():
            _check(type(key) is str, "json key")
            if zone:
                _check(not _FORBIDDEN.search(key), "private or downstream field")
                if key in ("stage", "response", "answer"):
                    _check(zone == "event", "nested event field")
                if key == "events":
                    _check(zone == "root", "nested events")
            child = "events" if zone == "root" and key == "events" else "data"
            _plain(value, zone=child if zone else None)
    elif type(x) is list:
        for value in x:
            _plain(value, zone=("event" if zone == "events" else "data") if zone else None)
    else:
        _check(x is None or type(x) in (str, int, bool)
               or type(x) is float and math.isfinite(x), "json type")


def _public(value):
    _check(not _PRIVATE.search(_encode(value).decode()), "private content")


def _string(x):
    return type(x) is str and bool(x.strip())


def _pin(value):
    return type(value) is str and bool(re.fullmatch("[0-9a-f]{64}", value))


def _duration(x):
    return type(x) in (float, int) and math.isfinite(x) and x >= 0


# The projection keeps stage markers in original order. Only these fields from
# upstream decisions are consumed by pair_guide and relation_completion.
_MARKERS = frozenset("""
plan retrieve select compose read intervals verify expand action policy choose_studies
propose_edits draft_ablation draft_fallback focus_core focus_papers focus_write route
report_check report_merge report_read study_check study_merge study_pick study_repair
study_expand scope_review scope_selection contrast_veto recheck_limits recheck_link
recheck_novel recheck_scope recheck_source reconsider_action reconsider_choice
reconsider_pick reconsider_verdict reconsider_write policy_check policy_comparison
policy_decision policy_edit policy_read policy_scope pair_compare dependency_confirm
dependency_joint dependency_local dependency_split check_revision check_sentence
claim_decision identity_repair locate_result readback report_contract binding_check
binding_coverage binding_decision binding_graph binding_write study_memory writer_input
primary_selection registry_search report_binding study_descriptor attribution_audit
context_locator context_verifier study_context allocation question_links report_links
relevance_selection coverage_read coverage_revision coverage_plan coverage_write
coverage_select clinical_review result_memory pool_abstention resolve_gap
""".split())
_DETAILS = {
    "study_map": "key name sources edges registrations findings",
    "scope_pool": "candidates eligible facets years new_reports",
    "scope_merge": "view selected relation fallback answer withheld_fills",
    "dependency_decision": "index removed reports reason",
    "policy_audit": "row removed supported kind sides",
    "pair_split": "spans",
    "pair_side": "key",
    "pair_relation": "spans",
}
_RESPONSES = {
    "scope_pick": "ids",
    "scope_revision": "violations",
    "scope_appeal": "violations",
    "contrast": "left right text kind",
    "contrast_check": "supported",
    "pair_split": "left right",
    "pair_side": "supported",
    "pair_relation": "faithful compatible kind basis",
}


def _projection(t):
    _check(type(t) is dict and set(t) == {
        "qid", "question", "plan", "docs", "rounds", "spans", "done",
        "events", "original", "prior_evidence"}, "pre-state fields")
    _plain(t, zone="root")
    _public(t)
    _check(_string(t["question"]) and all(type(t[k]) is dict for k in ("plan", "docs", "spans"))
           and all(type(t[k]) is list for k in ("rounds", "done", "events", "original",
                                                "prior_evidence")), "pre-state shape")
    _check(set(t["plan"]) <= {"queries", "facets", "min_year"}
           and all(type(v) is str for v in t["done"])
           and all(type(r) is dict and set(r) == {"tag", "queries"} for r in t["rounds"]),
           "upstream fields")
    for e in t["events"]:
        stage = e["stage"]
        _check(stage in _MARKERS or stage in _DETAILS or stage in _RESPONSES, "upstream stage")
        keys = {"stage", "usage", "seconds", "error"}.union(_DETAILS.get(stage, "").split())
        if stage in _RESPONSES:
            keys.add("response")
            obj = e.get("response", {})
            _check(type(obj) is dict and set(obj) <= set(_RESPONSES[stage].split()),
                   "scope provenance")
            for violation in obj.get("violations", []):
                _check(set(violation) == {"id", "reason"}, "scope challenge")
        _check(set(e) <= keys, "event projection")
        usage = e.get("usage")
        _check(usage is None or type(usage) is dict and set(usage) <= {
            "model", "prompt", "completion", "seconds", "finish"}, "upstream usage")
        if stage == "dependency_decision":
            _check(type(e["removed"]) is bool and type(e["index"]) is int and e["index"] > 0,
                   "dependency decision")
    for row in t["original"]:
        _check(set(row) == {"text", "spans"} and _string(row["text"])
               and type(row["spans"]) is list and row["spans"]
               and all(map(_string, row["spans"])), "original binding")
    ids = t["prior_evidence"]
    _check(all(map(_string, ids)) and len(set(ids)) == len(ids)
           and set(ids) <= t["spans"].keys(), "prior evidence")


def _state(api, trace):
    data = _copy(trace)
    return api.pipeline.State(answer=data.pop("original"), evidence=data.pop("prior_evidence"),
                              **data)


def _sources(api, state):
    # Match the native document view and *address*, including passage, section
    # and offset. A verbatim substring elsewhere is insufficient for a citation.
    by_doc = {}
    # study_map may use a registration anchor outside any answer card.
    for sid, span in state.spans.items():
        by_doc.setdefault(span["key"], set()).add(sid)
    for key, ids in by_doc.items():
        doc = state.docs[key]
        actual = {sp["id"]: sp for sp in api.pipeline.Harness.spans_of(None, doc)}
        _check(doc["key"] == key and all(state.spans[i] == actual.get(i) for i in ids),
               "source address")


def _candidate(cfg, flag):
    p1 = dict(enabled=True, order="uses_first", revision="preserve_explicit",
              relation_completion=True)
    optional = {"pair_structure", "pair_guide", "clinical_measure", "relation_witnesses", "evidence_rebind",
                "inline", "inline_card_evidence", "evidence_menu", "reminder",
                "guarded_position", "semantic_position"}
    opt = cfg["full_writer"]
    _check(type(opt) is dict and set(opt) <= set(p1) | optional | {"outcome_map"}
           and all(type(opt[k]) is type(v) and opt[k] == v for k, v in p1.items())
           and opt.get("outcome_map", "off") == "off"
           and all(opt.get(k, False) is False for k in optional), "plain P1 off required")
    _check((cfg["llm"]["model"], cfg["verifier"]["model"]) == MODELS
           and cfg["export"]["citation_field"] in ("record_id", "citation")
           and all(k in cfg for k in ("team_id", "submission_id")), "configuration")
    result = _copy(cfg)
    result["full_writer"][flag] = True
    return result


def _package(flag, science):
    # 00 authenticates the package before loading it. No path-based imports.
    root = sys.modules["medharness"]
    names = ("pipeline", "full_writer", "export", "_writer_contract",
             "comparison_completion", "relation_completion", flag)
    mods = [sys.modules["medharness." + name] for name in names]
    _check(all(type(m) is ModuleType and getattr(root, name) is m
               and m.__name__ == "medharness." + name for name, m in zip(names, mods))
           and mods[-1] is science, "science identity")
    pipeline, fw, export, p, ordinary, relation, _ = mods
    _check(fw.protocol is p and fw.export is export and relation.p is p
           and (p.QWEN, p.GPT) == MODELS and p.CAP == dict(zip(ROLES, CAPS))
           and getattr(science, "protocol" if flag == "pair_guide" else "p") is p,
           "science dependencies")
    return SimpleNamespace(pipeline=pipeline, fw=fw, export=export, p=p, ordinary=ordinary,
                           relation=relation, science=science,
                           validator=sys.modules["jsonschema"].Draft202012Validator)


def _bindings(api, flag):
    return (api.pipeline.State, api.pipeline.Harness.spans_of, api.fw.project, api.fw.deliver,
            api.fw.instruction, api.fw.expand, api.export.verbatim_issues, api.export.render,
            api.export.audit, api.p.wire, api.p.schema, api.p.admit, api.p.issues,
            api.p.local_keep, api.p.global_keep, api.ordinary.request, api.ordinary.apply,
            api.relation.offer, api.relation.request, api.relation.apply,
            api.science.request, api.science.lower, api.science.verify_delivery, api.science.pair_guide.instruction,
            api.validator, api.p.WRITE, digest([api.p.LOCAL, api.p.GLOBAL, api.p.ATOM, api.p.WHOLE]))


def _w1(api, state, off, flag):
    p = api.p
    payload, aliases, excluded = api.fw.project(state)
    if not payload["cards"]:
        return None, None, None, {}
    schema = p.schema(payload, "B")
    system = api.fw.instruction(off)
    _check(system == p.WRITE, "control instruction")
    control = p.wire("write", system, payload, schema)
    before = _encode([payload, aliases, excluded, schema])
    _check(flag == "pair_structure", "structural mode only")
    text, spec, pair, reason = api.science.request(state, payload, aliases, excluded)
    selected = p.wire("write", text, payload, spec)
    _check(bool(pair) == (selected != control), "structure treatment")
    target = dict(pair=pair)
    _check(before == _encode([payload, aliases, excluded, schema]), "projection drift")
    return control, selected, spec, target


def _admission(p, payload, rows):
    # As in the offline review meter, query the pure contract with the observed
    # prefix. A missing reply yields the next request, never a transport call.
    votes = {}
    while True:
        pending = []

        def lookup(tag, system, data, schema):
            if tag in votes:
                return votes[tag]
            pending.append((tag, p.wire(tag, system, data, schema), schema))
            return None

        result = p.admit(payload["sources"], rows, payload["question"], lookup)
        if not pending:
            return result
        step, = pending
        _check(step[0] == ("whole" if votes else "local"), "admission order")
        votes[step[0]] = yield step


def _expected(api, state, selected, schema):
    """One legal next handoff, reconstructed independently of deliver's mutable State."""
    payload, aliases, excluded = api.fw.project(state)
    draft = yield "write", selected, schema
    # Independently bind the native optional relation; never auto-attach any card.
    expected = api.science.reconstruct(state)
    pair = expected["pair"]
    _check(expected["eligible"] and expected["structured_w1_sha256"] == _sha(selected)
           and len(pair) == 2 and pair[0] != pair[1], "ineligible")
    choice = draft["relation"]
    _check(list(draft) == ["relation", "sentences"], "decision order")
    rest = draft["sentences"]
    _check(all(set(row["uses"]) != set(pair) for row in rest), "duplicate position")
    if choice["decision"] == "skip":
        _check(list(choice) == ["decision"], "skip")
        lowered = rest
        position = None
    else:
        _check(list(choice) == ["decision", "uses", "text"] and choice["decision"] == "describe"
               and choice["uses"] == pair and choice["text"].strip(), "choice")
        lowered = [dict(uses=choice["uses"], text=choice["text"])] + rest
        position = 1
    _check(1 <= len(lowered) <= 10, "combined length")
    draft = dict(sentences=lowered)
    decision = dict(offered=pair, decision=choice["decision"], position=position, selected=choice.get("uses", []))
    summary = dict(pair_structure=decision, original=state.answer, prior_evidence=state.evidence, order="uses_first",
                   revision="preserve_explicit", excluded_positions=excluded, aliases=aliases,
                   field_order=[list(s) for s in draft["sentences"]])
    # Exact duplicate-address normalization from the pinned CMP25 P1 branch.
    duplicates = []
    for i, sentence in enumerate(draft["sentences"], 1):
        ids = sentence["uses"]
        if len(ids) == 2 and ids[0] == ids[1]:
            duplicates.append(i)
            sentence["uses"] = ids[:1]
    if duplicates:
        summary["collapsed_uses_positions"] = duplicates
    summary["uses"] = [s["uses"] for s in draft["sentences"]]
    first = api.fw.expand(payload, draft)

    def bind(rows):
        return [dict(text=r["text"], spans=[aliases[i] for i in r["source_ids"]]) for r in rows]

    summary["first_draft"] = bind(first)
    offer = api.relation.offer(state, payload, aliases, summary["uses"], first)
    if offer is None:
        request = api.ordinary.request(payload["question"], payload["sources"], first, explicit=True)
    else:
        request = api.relation.request(payload, first, offer)
    completion = yield "complete", api.p.wire("write", *request), request[2]
    if offer is None:
        rows = api.ordinary.apply(first, completion)
        relation = dict(status="off_path", plan=None)
    else:
        rows, relation = api.relation.apply(first, offer, completion)
    summary.update(candidate=bind(rows), relation_completion=relation)
    checks = yield from _admission(api.p, payload, rows)
    admitted = [summary["candidate"][i - 1] for i in checks["final_indices"]]
    return dict(summary, **checks, admitted=admitted, fallback=not admitted,
                reason="delivered" if admitted else "empty_after_admission")


def _check_events(events, attempts):
    _check(len(events) == len(attempts), "terminal event count")
    for e, row in zip(events, attempts):
        usage = e["usage"]
        _check(set(e) == {"stage", "seconds", "usage", "request_sha256", "valid"}
               and e["stage"] == "full_writer_" + row["step"] and e["valid"] is True
               and e["request_sha256"] == row["request"] and _duration(e["seconds"])
               and set(usage) == {"model", "prompt", "completion", "seconds"}
               and _duration(usage["seconds"])
               and all(type(usage[k]) is type(row[k]) and usage[k] == row[k]
                       for k in ("model", "prompt", "completion")), "terminal event binding")


def _terminal(events, attempts, expected):
    _check(len(attempts) in (2, 3, 4) and expected is not None, "incomplete delivery")
    _check_events(events[:-1], attempts)
    event = events[-1]
    _check(event["stage"] == "full_writer" and event["usage"] is None
           and type(event["attempts"]) is int and event["attempts"] == len(attempts)
           and _duration(event["seconds"]) and _duration(event["elapsed"]), "Writer summary")
    actual = {k: v for k, v in event.items()
              if k not in {"stage", "seconds", "elapsed", "usage", "attempts"}}
    _check(digest(actual) == digest(expected), "Writer verdict")
    statuses = {2: ("no_valid_input",), 3: ("local_checked", "local_unresolved"),
                4: ("global_checked", "residual_unresolved", "bad_indices")}
    _check(expected["status"] in statuses[len(attempts)] and
           (expected["fallback"] or expected["status"] == "global_checked"), "terminal path")


def _reply(api, row, schema, response):
    _check(type(response) is dict, "response shape")
    _plain(response)
    for k in ("prompt", "completion", "status"):
        x = response.get(k)
        if type(x) is int and x >= 0:
            row[k] = x
    if response.get("finish") in ("stop", "length", "content_filter", "tool_calls"):
        row["finish"] = response["finish"]
    _check(set(response) == {"model", "status", "prompt", "completion", "finish", "value"}
           and response["model"] == row["model"] and row["status"] == 200
           and row["finish"] == "stop", "response binding")
    p, c, cap = row["prompt"], row["completion"], row["reserved"]
    _check(p is not None and c is not None and 0 < p <= 32768 - cap and 0 < c <= cap,
           "usage or context")
    value = response["value"]
    _public(value)
    _check(api.validator(schema).is_valid(value), "response schema")
    # JSON Schema considers 1.0 an integer. Native positions must be literal ints.
    if row["step"] == "local":
        _check(all(type(x["index"]) is int for x in value["sentences"]), "local index")
    if row["step"] == "whole":
        _check(all(type(x) is int for x in value["reject"]), "whole index")
    return dict(prompt=p, completion=c, finish="stop", value=_copy(value))


class _Handoff:
    """A single synchronous deliver call. There is no installed or default backend."""

    def __init__(self, api, planner, state, guard, attempts, transport, w1_pin):
        self.api, self.planner, self.state = api, planner, state
        self.guard, self.attempts, self.transport = guard, attempts, transport
        self.offset = len(state.events)
        self.pin, self.pending = w1_pin, next(planner)
        self.failed = self.verdict = None
        self.busy = self.closed = False

    def __call__(self, step, raw):
        # The native writer catches common exceptions. Poison this instance
        # before control returns to science, including on a pre-dispatch error.
        try:
            _check(not (self.busy or self.failed or self.closed), "stopped")
            self.busy = True
            result = self._send(step, raw)
            self.busy = False
            return result
        except Exception as exc:
            if not self.failed:
                self.failed = str(exc) if type(exc) is _Invalid else "backend error"
            raise _Invalid(self.failed) from None

    def _send(self, step, raw):
        self.guard()
        i = len(self.attempts)
        _check_events(self.state.events[self.offset:], self.attempts)
        _check(i < 4 and self.pending is not None and type(step) is str
               and step == STEPS[i] == self.pending[0] and type(raw) is bytes
               and raw == self.pending[1], "request order or bytes")
        request, schema = _sha(raw), self.pending[2]
        _check((i != 0 or request == self.pin)
               and all(r["request"] != request for r in self.attempts), "request pin")
        body = json.loads(raw, object_pairs_hook=self.api.fw._unique)
        role, cap, model = ROLES[i], CAPS[i], MODELS[int(i >= 2)]
        _check(body["model"] == model and type(body["max_tokens"]) is int
               and body["max_tokens"] == cap and body["temperature"] == body["seed"] == 0
               and _encode(body["response_format"]) == _encode(
                   dict(type="json_schema", json_schema=dict(name="output", schema=schema))),
               "request binding")
        row = dict(ordinal=i + 1, step=step, role=role, model=model, request=request,
                   reserved=cap, status=None, prompt=None, completion=None, finish=None, valid=False)
        self.attempts.append(row)
        try:
            response = self.transport(step, raw)
        except Exception:
            raise _Invalid("transport error") from None
        _check(not self.failed, "stopped")
        self.guard()
        reply = _reply(self.api, row, schema, response)
        row["valid"] = True
        try:
            self.pending = self.planner.send(_copy(reply["value"]))
        except StopIteration as done:
            self.pending, self.verdict = None, done.value
        return reply


def _linked(answer):
    return list(dict.fromkeys(i for row in answer for i in row["spans"]))


def _export(api, state, cfg):
    """Verify native sentence, reference and excerpt order against actual final links."""
    export = api.export
    field = cfg["export"]["citation_field"]
    _check(export.verbatim_issues(state) == [], "verbatim")
    row = export.render(state, cfg["team_id"], cfg["submission_id"], field)
    _plain(row)
    _public(row)
    encoded = (json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode()
    audit = export.audit([row])
    _check(audit["warnings"] == [] and audit["counts"]["questions"] == 1, "export audit")
    refs, entries, lines = {}, [], []
    for n, sentence in enumerate(state.answer, 1):
        numbers = []
        for sid in sentence["spans"]:
            key = state.spans[sid]["key"]
            number, ids = refs.setdefault(key, (str(len(refs) + 1), []))
            if sid not in ids:
                ids.append(sid)
            if number not in numbers:
                numbers.append(number)
        entries.append({f"sentence{n}": dict(text=sentence["text"], supported_citations=numbers)})
        lines.append(export._with_marker(sentence["text"], numbers))
    references, citations = [], []
    for key, (number, ids) in refs.items():
        doc = state.docs[key]
        references.append({"reference_id": number,
                           "ref_excerpt": " ... ".join(state.spans[i]["text"] for i in ids),
                           field: export.record_id(doc)})
        citations.append(f"[{number}] {export.citation(doc)}")
    expected = dict(metadata=dict(team_id=cfg["team_id"], submission_id=cfg["submission_id"],
                                  info_need_id=state.qid, info_need=state.question),
                    response_str=" ".join(lines) + ("\nReferences\n" + "\n".join(citations)
                                                    if citations else ""),
                    sentences=entries, references=references)
    _check(_encode(row) == _encode(expected)
           and encoded == (json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode(),
           "export links")
    return encoded, len(refs)


def _result(base, state, verdict, attempts, answer_bytes, refs, targets):
    admitted = verdict["final_indices"]
    linked = _linked(state.answer)
    relation = verdict["relation_completion"]
    plan = relation["plan"]
    added = [verdict["aliases"][label] for label in relation.get("added", [])]
    exported = added if plan and plan["position"] in admitted else []
    drafted = list(dict.fromkeys(card for use in verdict["uses"] for card in use))
    retained = list(dict.fromkeys(card for i in admitted for card in verdict["uses"][i - 1]))
    targets = dict(targets, choice=verdict["pair_structure"])
    if "pair" in targets:
        pair = set(targets["pair"])
        targets["joint_positions"] = [i for i, use in enumerate(verdict["uses"], 1)
                                      if set(use) == pair]
        targets["joint_admitted"] = [i for i in targets["joint_positions"] if i in admitted]
    else:
        targets["linked_measure_sources"] = [label for label in targets["measure_sources"]
                                             if verdict["aliases"][label] in linked]
    flags = verdict["flags"]
    valid = [i for i, issues in enumerate(flags, 1) if not issues]
    # Do not copy the native final event. It contains draft text and can
    # contain the full relation decision. Preserve derivations and digests only.
    trace = dict(qid=state.qid, pre_state_sha256=base["pre_state_sha256"],
                 dependency_sha256=base["dependency_sha256"], target=targets,
                 excluded_positions=verdict["excluded_positions"], aliases=verdict["aliases"],
                 uses=verdict["uses"], collapsed_uses_positions=verdict.get("collapsed_uses_positions", []),
                 draft_sha256=digest(verdict["first_draft"]), candidate_sha256=digest(verdict["candidate"]),
                 drafted_cards=drafted, admitted_cards=retained,
                 flags=flags, static_pass=valid, kept=verdict["kept"], final_indices=admitted,
                 relation_completion=dict(status=relation["status"], plan=plan, added=added,
                                          exported_additions=exported),
                 answer_sha256=digest(state.answer), evidence=state.evidence,
                 linked_by_sentence=[s["spans"] for s in state.answer], linked_evidence=linked,
                 events=state.events[-1-len(attempts):-1],
                 terminal=dict(stage="full_writer", attempts=len(attempts), reason=verdict["reason"],
                               status=verdict["status"], fallback=verdict["fallback"]))
    _public(trace)
    summary = dict(base, noop=False, attempts=len(attempts), fallback=verdict["fallback"],
                   reason=verdict["reason"], status=verdict["status"],
                   completion_path="relation_completion" if plan else "ordinary",
                   relation_status=relation["status"], exported_additions=len(exported),
                   coverage=dict(original=len(verdict["original"]), cards=len(verdict["original"])
                                 - len(verdict["excluded_positions"]), candidate=len(flags),
                                 drafted_cards=len(drafted), admitted_cards=len(retained),
                                 static=len(valid), local=len(verdict["kept"]), final=len(admitted),
                                 exported=len(state.answer), linked=len(linked), refs=refs),
                   prompt=sum(r["prompt"] for r in attempts), completion=sum(r["completion"] for r in attempts),
                   export_sha256=_sha(answer_bytes), trace_sha256=digest(trace),
                   attempts_sha256=digest(attempts))
    return Result(summary, answer_bytes, _copy(trace), tuple(r.copy() for r in attempts))


def _run(release, trace, option, science, cfg, expected, transport, attempts):
    _check(type(release) is Release and _string(release.qid)
           and type(release.control_commit) is str and release.control_commit == CONTROL
           and all(_pin(x) for x in (release.pre_state_sha256, release.dependency_sha256,
                                      release.cfg_sha256))
           and all(x is None or _pin(x) for x in (release.control_w1_sha256, expected)), "release")
    _check(type(option) is str and option in OPTIONS and callable(transport), "option or backend")
    flag = option.split("@")[0]
    _projection(trace)
    _plain(cfg)
    _check(type(cfg) is dict and trace["qid"] == release.qid
           and digest(trace) == release.pre_state_sha256
           and digest(trace["events"]) == release.dependency_sha256
           and digest(cfg) == release.cfg_sha256, "release binding")
    api = _package(flag, science)
    frozen = _bindings(api, flag)
    candidate = _candidate(cfg, flag)
    harness = SimpleNamespace(cfg=candidate)
    snapshot, state = _state(api, trace), _state(api, trace)
    size = len(trace["events"])
    original = state.answer, state.evidence
    restored = dict(vars(snapshot))
    restored["original"] = restored.pop("answer")
    restored["prior_evidence"] = restored.pop("evidence")
    _check(digest(restored) == release.pre_state_sha256, "State reconstruction")
    state_pin = _sha(_encode(vars(snapshot)))
    cfg_pin = _sha(_encode(candidate))
    inputs = _sha(_encode([trace, cfg]))
    base = dict(qid=release.qid, option=option, control_commit=CONTROL,
                pre_state_sha256=release.pre_state_sha256, dependency_sha256=release.dependency_sha256,
                cfg_sha256=release.cfg_sha256, candidate_cfg_sha256=digest(candidate),
                control_w1_sha256=release.control_w1_sha256, w1_sha256=expected)

    def guard(*, final=False):
        _check(_sha(_encode([trace, cfg])) == inputs and harness.cfg is candidate
               and _sha(_encode(candidate)) == cfg_pin, "input drift")
        _check(_bindings(_package(flag, science), flag) == frozen, "dependency drift")
        before = dict(vars(state), events=state.events[:size])
        if final:
            before.update(answer=original[0], evidence=original[1])
        _check(_sha(_encode(before)) == state_pin == _sha(_encode(vars(snapshot))),
               "upstream mutation")

    _sources(api, snapshot)
    control, selected, schema, targets = _w1(api, snapshot, _copy(cfg["full_writer"]), flag)
    guard()
    _check((None if control is None else _sha(control)) == release.control_w1_sha256
           and (None if selected is None else _sha(selected)) == expected, "W1 pins")
    if selected == control:
        reason = "no_single_report" if selected is None else "unchanged_w1"
        return Result(dict(base, noop=True, reason=reason, attempts=0, prompt=0, completion=0,
                           fallback=None, export_sha256=None, trace_sha256=None,
                           attempts_sha256=digest([])), None, None, ())

    planner = _expected(api, snapshot, selected, schema)
    handoff = _Handoff(api, planner, state, guard, attempts, transport, expected)
    try:
        guard()
        api.fw.deliver(harness, state, backend=handoff)
    finally:
        handoff.closed = True
        planner.close()
    if handoff.failed:
        raise _Invalid(handoff.failed)
    guard(final=True)
    verdict = handoff.verdict
    _terminal(state.events[size:], attempts, verdict)
    audit = api.science.verify_delivery(snapshot, state, structured=True)
    _check(audit["request_sha256"] == {r["step"]:r["request"] for r in attempts}
           and audit["decision"] == verdict["pair_structure"]["decision"]
           and audit["selected"] == verdict["pair_structure"]["selected"]
           and audit["final_indices"] == verdict["final_indices"], "audit drift")
    answer = snapshot.answer if verdict["fallback"] else verdict["admitted"]
    evidence = snapshot.evidence if verdict["fallback"] else list(dict.fromkeys(
        snapshot.evidence + _linked(answer)))
    _check(digest([state.answer, state.evidence]) == digest([answer, evidence]), "output drift")
    pin = _sha(_encode(vars(state)))
    answer_bytes, refs = _export(api, state, candidate)
    guard(final=True)
    _check(pin == _sha(_encode(vars(state))), "export mutation")
    return _result(base, state, verdict, attempts, answer_bytes, refs, targets)


def run(*, release, trace, option, science, cfg, expected_w1_sha256, transport):
    """Check one released OFF state and consume at most one conditional Writer path."""
    attempts = []
    try:
        return _run(release, trace, option, science, cfg, expected_w1_sha256, transport, attempts)
    except _Invalid as exc:
        label = str(exc)
    except Exception:
        label = "invalid input or scientific error"
    # Raise outside the handler. No transport exception chain or reply in the public error.
    raise Abort(label, attempts)
