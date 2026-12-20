"""Synthetic reachability tests. No model, evaluation labels or clinical inputs."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from medharness.evidence_first import ROLES
from medharness.pipeline import Harness, State
from scripts.ef4c_pool import replay


def setup_case(labels, articles, selected):
    docs = {key: dict(key=key, title="", abstract=abstract)
            for key, abstract in articles.items()}
    spans = {sp["id"]: sp for k in selected for sp in Harness.spans_of(None, docs[k])}
    evidence = list(spans)
    plan = dict(facets=labels)
    events = [dict(stage="plan", plan=plan), dict(stage="retrieve"),
              dict(stage="select", pool=list(docs), spans=evidence)]
    return State("fake", "What changed?", plan=plan, events=events, evidence=evidence,
                 spans=spans, docs=docs)


def read(key, n=1, rows=None, count=2):
    return dict(stage="evidence_ids", sources=[f"{key}#a{k}" for k in range(n)],
                response=dict(rows=rows if rows is not None else
                              [dict(result=1, context=[], requirements=[1, 2])]),
                requested=list(range(1, count+1)))


def bind(key="1", req=(1, 2), **updates):
    response = dict(dict.fromkeys(ROLES, 0), bound=True, outcome=1)
    response.update(updates)
    return dict(stage="bind_finding", sources=[key + "#a0"], requests=list(req),
                response=response, error=None)


def scope(key="1", req=(1, 2), relevant=(1, 2), mismatch=False):
    return dict(stage="finding_scope", sources=[key + "#a0"], requests=list(req),
                response=dict(relevant=list(relevant), mismatch=mismatch), error=None)


class PoolReplayTest(TestCase):
    def setUp(self):
        self.s = setup_case(["nectar", "pollen"], {"1": "Plants blossomed.",
                            "2": "Pollen appeared.", "3": "Clouds passed.",
                            "4": "Nectar increased.", "5": "Nectar increased."}, ["1"])
        self.events = self.s.events + [read("1"), bind(), scope()]

    @patch("medharness.evidence_first._ask_json", side_effect=AssertionError)
    def test_closed_first_read_and_targeted_reopening(self, ask):
        before = deepcopy(self.s)
        report = replay(self.s, self.events)
        self.assertEqual(self.s, before)
        seen, first, second, all_open = report["scenarios"]
        self.assertFalse(seen["triggered"])
        self.assertEqual(seen["sources"], [])
        self.assertEqual(seen["old_sources"], [])
        self.assertEqual(first["open"], [1])
        self.assertEqual(first["ranking"], ["4", "5", "2", "3"])
        self.assertEqual(first["reranked"], ["4", "5"])
        self.assertEqual(first["old_top2"], ["2", "3"])
        self.assertEqual(first["old_sources"], ["1#a0", "2#a0", "3#a0"])
        self.assertEqual(first["sources"], ["1#a0", "4#a0", "5#a0"])
        self.assertEqual(second["open"], [2])
        self.assertEqual(second["reranked"], ["2", "3"])
        self.assertEqual(all_open["open"], [1, 2])
        self.assertEqual(all_open["reranked"], ["2", "4"])
        ask.assert_not_called()

    def test_only_linked_facets_reopen_and_followup_is_ignored(self):
        events = self.events[:-1] + [scope(relevant=(2,))]
        extra = [dict(stage="resolve_gap", initial=["ignored"], sources=["99#a0"]), bind("99")]
        report = replay(self.s, events + extra)
        self.assertEqual(report, replay(self.s, events))
        self.assertEqual([r["ids"] for r in report["initial"]], [[], ["V1"]])
        variants = report["scenarios"]
        self.assertEqual([v["name"] for v in variants], ["observed", "reopen_2", "reopen_all"])
        self.assertEqual([v["open"] for v in variants], [[1], [1, 2], [1, 2]])

    def test_invalid_role_promotes_rereading_an_unbound_paper(self):
        docs = {str(i): "Natural nectar." for i in range(1, 6)}
        docs["5"] = "Heavy rain."
        s = setup_case(["nectar", "pollen"], docs, list(docs))
        events = s.events + [read(k, rows=[]) for k in ("1", "2", "3", "4")]
        events.extend([read("5"), bind("5", outcome=2)])
        report = replay(s, events)
        self.assertEqual(report["reasons"][1], [("unbound", "5")])
        self.assertEqual(report["initial"][0]["status"], "unbound result")
        self.assertEqual(report["scenarios"][0]["reread"], ["5", "1", "2", "3"])
        self.assertEqual(report["scenarios"][0]["reranked"], [])

    def test_mismatch_and_abstention_cannot_create_a_link(self):
        for events, status in [(self.events[:-1] + [scope(mismatch=True)], "scope mismatch"),
                               (self.s.events + [dict(stage="pool_abstention", sources=["1#a0"],
                                                      key="1")], "no verified link")]:
            result = replay(self.s, events)
            self.assertEqual(result["initial"][0]["status"], status)
            self.assertEqual(len(result["scenarios"]), 2)

    def test_identical_context_merges_and_different_context_preserves_first(self):
        s = setup_case(["nectar", "pollen"], {"1": "Plants blossomed. Rain fell."}, ["1"])
        for ctx, expected in [([], ["V1"]), ([2], [])]:
            rows = [dict(result=1, context=[], requirements=[1]),
                    dict(result=1, context=ctx, requirements=[2])]
            events = s.events + [read("1", 2, rows), bind(req=[1]), scope(req=[1], relevant=[1]),
                                 bind(req=[2]), scope(req=[2], relevant=[2])]
            if ctx:
                for event in events[-2:]:
                    event["sources"].append("1#a1")
            result = replay(s, events)
            self.assertEqual(result["initial"][1]["ids"], expected)

    def test_abstract_limit_applies_to_both_orders(self):
        long = " ".join(f"Observation {i} involved extra pollen." for i in range(18))
        s = setup_case(["pollen"], {"1": "Rain fell.", "2": long}, ["1"])
        events = s.events + [read("1", count=1, rows=[])]
        observed = replay(s, events)["scenarios"][0]
        self.assertEqual(observed["sources"], ["1#a0"] + [f"2#a{i}" for i in range(14)])
        self.assertEqual(observed["old_sources"], observed["sources"])

    def test_broken_first_read_or_changed_selection_fails(self):
        for index, key, value in [(2, "pool", []), (3, "sources", ["9#a0"]),
                                  (4, "requests", [2]), (5, "stage", "resolve_gap")]:
            events = deepcopy(self.events)
            events[index][key] = value
            with self.assertRaises(ValueError):
                replay(self.s, events)
