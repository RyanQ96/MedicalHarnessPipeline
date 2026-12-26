"""In-memory conditional suffix for one externally admitted reference repair."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

from medharness import (export, full_writer, llm, question_scope, reconsider, result_direction,
                        scope_synthesis as scope, study_binding, study_direction)
from medharness.pipeline import State


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False).encode()


def _replace(s, candidates, old, replacement):
    _require(set(old) == {"text", "spans"} and isinstance(old["spans"], list), "invalid card")
    matches = [cid for cid, row in candidates.items() if row == old]
    _require(len(matches) == 1 and old not in s.answer, "expected one unretained card")
    checks = [e for e in s.events if e["stage"] in ("study_check", "report_check")
              and e.get("candidate") == old and e.get("accepted") is True]
    _require(len(checks) == 1 and checks[0]["stage"] == "study_check", "ambiguous check")
    check = checks[0]
    path = old["spans"]
    key = check["key"]
    _require(scope.keys(s, old) == [key] and not check.get("error") and not check.get("flags")
             and sum(e["stage"] == "study_map" and e["key"] == key for e in s.events) == 1,
             "invalid prior check")
    # Native provenance requires a preceding source window, a single paper,
    # distinct addresses, and an unambiguous result prefix before any context.
    lines = result_direction._results(s.events, s.spans, old, old)
    _require(lines and check["result_ids"] == path[:len(lines)], "ambiguous links")
    linked = [s.spans[i] for i in path]
    doc = s.docs[key]
    _require(doc["key"] == key == doc["pmid"] and all(
        sp["id"].startswith(doc["pmcid"] + ":" if sp["view"] == "fulltext" else key + "#")
        for sp in linked), "broken source address")
    result, context = linked[:len(lines)], linked[len(lines):]
    edits = [(sid, edit[2]) for sid in check["result_ids"]
             if (edit := study_direction.reference_edit(old["text"], result, context, sid))]
    _require(len(edits) == 1, "ambiguous reference edit")
    (sid, text), = edits
    cid, = matches
    revised = dict(candidates[cid], text=text)
    _require(check.get("orientation_span", sid) == sid and replacement == revised,
             "expected the exact reference edit")
    token = text.strip().casefold()
    _require(not any(scope.keys(s, row) == [key] and row["text"].strip().casefold() == token
                     for row in candidates.values()), "candidate collision")
    # Rebind the slot, never a field on a row shared with a historical event.
    candidates[cid] = revised
    return cid


class _Wire(BaseException):
    pass


class _Escape(BaseException):
    pass


def _capture(url, data, headers):
    signal = _Wire("unrouted native chat")
    signal.raw = data
    raise signal


_CLOSED = SimpleNamespace(request=SimpleNamespace(Request=_capture), error=llm.urllib.error)


def _wire(call, *args, **kwargs):
    _require(llm.urllib is _CLOSED, "outside offline context")
    try:
        call(*args, **kwargs)
    except _Wire as captured:
        return captured.raw
    raise ValueError("missing native wire")


@contextmanager
def _offline():
    # Only change the harness module bindings in this dedicated process.
    # LLM.chat reaches Request after serialization, before any URL handling.
    _require(llm.urllib is not _CLOSED, "nested suffix")
    with patch.object(llm, "urllib", _CLOSED), patch.object(full_writer, "HTTPConnection", None):
        try:
            yield
        except _Escape as stop:
            raise stop.__cause__ from None


_STAGES = {"scope_review", "scope_pick", "scope_revision", "scope_appeal", "contrast", "contrast_check",
           "reconsider_pick", "recheck_source", "recheck_scope", "recheck_novel", "recheck_limits",
           "write", "complete", "local", "whole", "rebind_local", "rebind_whole"}


def _send(transport, stage, raw):
    try:
        _require(stage in _STAGES, "unexpected route")
        reply = transport(stage, raw)
        _require(set(reply) == {"prompt", "completion", "finish", "value"}
                 and type(reply["prompt"]) is int and type(reply["completion"]) is int
                 and isinstance(reply["finish"], str)
                 and (reply["value"] is None or isinstance(reply["value"], dict)), "transport contract")
        return reply
    except Exception as error:
        # Native ask/deliver catch ordinary exceptions for model fallbacks.
        raise _Escape from error


def _route(transport, first, *, first_stage="scope_review"):
    native = scope._call

    def call(s, client, stage, *args):
        def chat(*a, **kw):
            start = time.time()
            raw = _wire(client.chat, *a, **kw)
            if stage == first_stage and raw != first:
                raise ValueError("first wire drift")
            reply = _send(transport, stage, raw)
            usage = dict(model=client.model, prompt=reply["prompt"], completion=reply["completion"],
                         seconds=round(time.time() - start, 3), finish=reply["finish"])
            return reply["value"], usage

        return native(s, SimpleNamespace(chat=chat), stage, *args)

    return patch.object(scope, "_call", call)


@dataclass(frozen=True)
class FrozenScope:
    cfg: dict
    state: State
    papers: list
    candidates: dict
    old: dict
    replacement: dict
    expected_sha256: str

    def _prepare(self):
        cfg, s = self.cfg, self.state
        _require(cfg["scope_synthesis"]["view"] == "G" and cfg["reconsider"]["mode"] == "check"
                 and cfg["reconsider"]["confirm"] is True and cfg["full_writer"]["enabled"] is True
                 and cfg["full_writer"].get("outcome_map", "off") == "off", "wrong suffix settings")
        _require(isinstance(self.papers, list) and len(set(self.papers)) == len(self.papers)
                 and set(self.papers) <= s.docs.keys(), "invalid papers")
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

        _require(all(e["stage"] in ("report_read", "report_check", "report_merge", "study_map",
                                    "study_check", "study_merge", "study_pick", "scope_selection")
                     and structural(e)
                     for e in s.events), "expected structural prefix only")
        constraint = question_scope.years(s.question)
        candidates = scope.eligible_candidates(s, constraint.accepts)
        _require(_bytes(candidates) == _bytes(self.candidates), "frozen pool drift")
        nodes = {e["key"]: e for e in s.events if e["stage"] == "study_map"}
        # scope.prepare tail only. Its prefix would read papers and run more checks.
        info = {key: scope.metadata(s, key, nodes) for r in candidates.values() for key in scope.keys(s, r)}
        options = {i: dict(finding=r["text"], reports=scope.keys(s, r)) for i, r in candidates.items()}
        data = dict(question=s.question, reports=info, options=options)
        args = (scope._SCOPE, data, scope._SCOPE_SCHEMA, 1050)
        h = SimpleNamespace(cfg=cfg, llm=llm.LLM(**cfg["llm"]))
        base = _wire(study_binding.ask, h.llm, *args)
        _require(sha256(base).hexdigest() == self.expected_sha256, "scope_review SHA mismatch")
        cid = _replace(s, candidates, self.old, self.replacement)
        options[cid]["finding"] = candidates[cid]["text"]
        first = _wire(study_binding.ask, h.llm, *args)
        _require(first != base, "unchanged request")
        return first, h, args, candidates, nodes, constraint

    def first_wire(self):
        with _offline():
            return self._prepare()[0]

    def run(self, transport, *, team_id, submission_id, citation_field="record_id"):
        with _offline():
            frozen = deepcopy(self)
            first, h, args, candidates, nodes, constraint = frozen._prepare()
            s = frozen.state
            prefix = len(s.events)
            with _route(transport, first):
                out = scope._call(s, h.llm, "scope_review", *args)
                facets = scope.clean_facets(out, candidates)
                admitted = {k for f in facets for k in f["ids"]}
                pool = {k: v for k, v in candidates.items() if k in admitted}
                s.log("scope_pool", time.time(), candidates=candidates, eligible=list(pool), facets=facets,
                      years=vars(constraint), new_reports=frozen.papers)
                scope.finish(h, s, (pool, nodes, facets), view="G")
                reconsider.run(h, s)
            full_writer.deliver(h, s, backend=lambda tag, raw: _send(transport, tag, raw))
            return dict(state=s, historical_events=prefix,
                        export=export.render(s, team_id, submission_id, citation_field))
