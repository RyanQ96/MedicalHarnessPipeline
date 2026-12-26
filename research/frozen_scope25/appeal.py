"""Conditional scope appeal from authenticated structural inputs, without prefix replies."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import time

from medharness import export, full_writer, llm, reconsider, scope_synthesis as scope, study_binding
from .suffix import FrozenScope, _offline, _require, _route, _send, _wire


_CONSUMED = ("scope_review", "scope_pick", "scope_revision", "scope_appeal")


def _ids(ids, allowed):
    return (isinstance(ids, list) and all(isinstance(i, str) and i in allowed for i in ids)
            and len(ids) == len(set(ids)))


def _evidence(s, pool, challenged, proposals):
    """The native view can omit stale or over-budget lines. Such a case cannot run here."""
    _require(list(proposals) == challenged, "appeal ID drift")
    for cid, item in proposals.items():
        path = pool[cid]["spans"]
        _require(path and _ids(path, s.spans) and not item.get("incomplete")
                 and item["text"] == pool[cid]["text"], "incomplete appeal evidence")
        expected = {}
        for sid in path:
            sp = s.spans[sid]
            if sp["view"] == "fulltext":
                pmcid = s.docs[sp["key"]]["pmcid"]
                _require(sum(d.get("pmcid") == pmcid for d in s.docs.values()) == 1, "ambiguous passage")
            expected.setdefault(sp["key"], {})[sid] = sp["text"]
        for key in expected:
            _require(sum(e["stage"] == "study_map" and e["key"] == key for e in s.events) <= 1,
                     "ambiguous study map")
        reports = [(r.get("pmid") or r.get("pmcid"), r["evidence"]) for r in item["reports"]]
        _require(reports == list(expected.items()), "appeal citation drift")


def _appeal_wire(client, request):
    return _wire(study_binding.ask, client, request["system"], request["data"],
                 request["schema"], request["limit"])


@dataclass(frozen=True)
class FrozenAppeal:
    case: FrozenScope
    facets: list
    selected: list
    challenged: list
    direct_picked: list
    expected_sha256: list

    def _prepare(self):
        s = self.case.state
        _require(self.case.cfg["scope_synthesis"].get("facet_appeal") is True, "facet appeal disabled")
        review, h, _, candidates, nodes, constraint = self.case._prepare()
        limit = h.cfg["focus"]["max_sentences"]
        # Validate the projection as supplied. Never infer picks from the final witnesses.
        _require(isinstance(self.facets, list) and self.facets and all(
            isinstance(f, dict) and set(f) == {"part", "ids"} and isinstance(f["part"], str)
            and _ids(f["ids"], candidates) for f in self.facets)
            and scope.clean_facets({"facets": self.facets}, candidates) == self.facets, "invalid frozen facets")
        admitted = {i for f in self.facets for i in f["ids"]}
        pool = {i: row for i, row in candidates.items() if i in admitted}
        _require(_ids(self.selected, pool) and _ids(self.direct_picked, self.selected)
                 and scope.preserve(self.direct_picked, self.facets, pool, limit) == self.selected,
                 "inconsistent frozen selection")
        _require(self.challenged and _ids(self.challenged, self.selected)
                 and self.challenged == [i for i in self.selected if i in self.challenged],
                 "expected a nonempty ordered challenge")
        shared = pool, nodes, self.facets
        pick = scope._pick_request(s, shared, "G", limit)
        revision = scope._revision_request(s, shared, self.selected)
        challenged = {i: revision[1]["proposals"][i] for i in self.challenged}
        verifier = llm.LLM(**h.cfg["verifier"])
        original = scope._appeal_request(s, pool, nodes, challenged, facet_appeal=False)
        wires = [review, _wire(study_binding.ask, h.llm, *pick), _wire(study_binding.ask, h.llm, *revision),
                 _appeal_wire(verifier, original)]
        pins = [sha256(w).hexdigest() for w in wires]
        _require(pins == self.expected_sha256, "consumed request SHA mismatch")
        request = scope._appeal_request(s, pool, nodes, challenged, facet_appeal=True)
        _evidence(s, pool, self.challenged, request["data"]["proposals"])
        first = _appeal_wire(verifier, request)
        _require(first not in wires, "consumed first wire")
        return first, h, candidates, shared, challenged, constraint

    def first_wire(self):
        with _offline():
            return self._prepare()[0]

    def run(self, transport, *, team_id, submission_id, citation_field="record_id"):
        with _offline():
            frozen = deepcopy(self)
            first, h, candidates, shared, challenged, constraint = frozen._prepare()
            s = frozen.case.state
            s.log("scope_pool", time.time(), candidates=candidates, eligible=list(shared[0]), facets=frozen.facets,
                  years=vars(constraint), new_reports=frozen.case.papers)
            prefix = len(s.events)
            checkpoint = dict(pre_edit_sha256=frozen.case.expected_sha256,
                              consumed_sha256=dict(zip(_CONSUMED, frozen.expected_sha256)),
                              facets=frozen.facets, selected=frozen.selected, challenged=frozen.challenged,
                              direct_picked=frozen.direct_picked)

            def fresh(stage, raw):
                _require(stage not in _CONSUMED[:3] and sha256(raw).hexdigest() not in frozen.expected_sha256,
                         "consumed request")
                return transport(stage, raw)

            with _route(fresh, first, first_stage="scope_appeal"):
                scope.appeal_and_merge(h, s, shared, "G", picked=frozen.direct_picked,
                                       selected=frozen.selected, challenged=challenged)
                reconsider.run(h, s, frozen_challenged=frozen.challenged)
            full_writer.deliver(h, s, backend=lambda tag, raw: _send(fresh, tag, raw))
            return dict(state=s, historical_events=prefix, checkpoint=checkpoint,
                        export=export.render(s, team_id, submission_id, citation_field))
