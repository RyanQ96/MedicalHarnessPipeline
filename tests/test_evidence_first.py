"""Offline contract checks for the pre-answer Evidence-First path."""
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import evidence_first as ef
from medharness.pipeline import Harness, State


def paper(key, abstract):
    return dict(key=key, pmid=key, title=f"Report {key}", year=2017, abstract=abstract)


def binding(**roles):
    return dict(dict.fromkeys(ef.ROLES, 0), bound=True, **roles)


class EvidenceFirstTest(TestCase):
    def setUp(self):
        docs = {"1": paper("1", "Adults received placebo. At week 12, 43% responded."),
                "2": paper("2", "Children received placebo. At week 12, 62% responded.")}
        spans = {sp["id"]: sp for doc in docs.values() for sp in Harness.spans_of(None, doc)}
        self.s = State("offline", "What did the 2017 trial find?",
                       docs=docs, spans=spans, evidence=["1#t", "1#a0", "1#a1"])
        self.h = SimpleNamespace(llm=Mock(), cfg={"verifier": {}})
        self.source = {1: "1#a0", 2: "1#a1", 3: "1#t", 4: "2#a0"}
        self.row = dict(requirements=[1], result=2, context=[1])
        self.req = {1: "response in adults", 2: "harms"}
        self.candidate = (["1#a1", "1#a0"], [1])

    def test_anchor_first_and_duplicate_ids_removed(self):
        row = dict(self.row, requirements=[1, 1], context=[1, 2, 1])
        self.assertEqual(ef.parse(self.s, self.source, row, self.req), self.candidate)

    def test_rejects_unknown_noninteger_cross_report_and_title_ids(self):
        for changes in (dict(requirements=[]), dict(requirements=[3]), dict(requirements=[True]),
                        dict(result=5), dict(result=True), dict(result=3), dict(result="2"),
                        dict(context=[3]), dict(context=[4]), dict(context=[0]), dict(context=[False])):
            with self.subTest(changes=changes):
                self.assertIsNone(ef.parse(self.s, self.source, dict(self.row, **changes), self.req))

    def test_corrupt_report_join_fails_closed(self):
        self.s.docs["1"]["pmid"] = "2"
        with self.assertRaisesRegex(ValueError, "Invalid span join"):
            ef.parse(self.s, self.source, self.row, self.req)

    def test_blind_roles_then_question_and_publication_scope(self):
        verifier = Mock()
        verifier.chat.side_effect = [(binding(statistic=1, population=2), {}),
                                     (dict(relevant=[1], mismatch=False), {})]
        entry, reason, events = ef.verify(verifier, self.s, self.req, self.candidate)
        self.assertEqual(reason, "linked")
        self.assertEqual([e["stage"] for e in events], ["bind_finding", "finding_scope"])
        blind, scope = [json.loads(c.args[0][1]["content"]) for c in verifier.chat.call_args_list]
        self.assertEqual(blind, {"lines": {"1": "At week 12, 43% responded.",
                                          "2": "Adults received placebo."}})
        self.assertEqual(scope["question"], self.s.question)
        self.assertEqual(scope["publication"], dict(pmid="1", indexed_report_year=2017))
        self.assertEqual(scope["requested"], {"1": self.req[1]})
        self.assertEqual(entry["roles"], dict(population=["1#a0"], statistic=["1#a1"]))
        self.assertIn("identity", entry["absent"])
        self.assertEqual(entry["status"], "verified")
        self.assertEqual(entry["requirements"], [self.req[1]])

    def test_bad_role_never_reaches_scope(self):
        for bad in (3, -1, True, "2"):
            with self.subTest(bad=bad):
                verifier = Mock()
                verifier.chat.return_value = (binding(population=bad), {})
                result, reason, _ = ef.verify(verifier, self.s, self.req, self.candidate)
                self.assertEqual((result, reason), (None, "unbound"))
                verifier.chat.assert_called_once()

    def test_scope_cannot_add_unrequested_link_or_override_mismatch(self):
        for scope, status in [(dict(relevant=[1], mismatch=True), "mismatch"),
                              (dict(relevant=[2], mismatch=False), "unresolved")]:
            with self.subTest(scope=scope):
                verifier = Mock()
                verifier.chat.side_effect = [(binding(), {}), (scope, {})]
                finding, reason, _ = ef.verify(verifier, self.s, self.req, self.candidate)
                self.assertEqual((finding, reason), (None, status))

    def test_gap_classification_protects_verified_findings(self):
        labels = ["response", "harms", "dose", "survival"]
        accepted = {"V1": dict(requirements=["response"])}
        reasons = {1: [("mismatch", "2")], 2: [("mismatch", "1")], 3: [("unbound", "1")]}
        gaps = ef.gap_rows(labels, accepted, reasons)
        self.assertEqual([(g["status"], g["next_action"], g["ids"]) for g in gaps], [
            ("linked", "protect", ["V1"]), ("scope mismatch", "check attribution", []),
            ("unbound result", "reread context", []), ("no verified link", "inspect pool", [])])

    @patch("medharness.evidence_first.LLM")
    def test_recovery_uses_only_original_pool_and_remaining_requirements(self, verifier):
        self.s.docs["3"] = paper("3", "Harms were found in 98% of all participants.")
        self.s.docs["2"]["passages"] = {"PMC2:1": dict(text="Harms were recorded.", section="Results")}
        self.s.plan = dict(facets=list(self.req.values()))
        self.s.events = [dict(stage="plan"), dict(stage="retrieve", top=[("3", 100)]),
                         dict(stage="select", pool=["1", "2"])]
        self.h.llm.chat.side_effect = [(dict(rows=[self.row]), {}), (dict(rows=[]), {})]
        verifier.return_value.chat.side_effect = [(binding(population=2), {}),
                                                  (dict(relevant=[1], mismatch=False), {})]
        _, accepted, gaps = ef.plan(self.h, self.s)
        resolution, = (e for e in self.s.events if e["stage"] == "resolve_gap")
        self.assertEqual(resolution["reread"], ["1"])
        self.assertEqual(resolution["reranked"], ["2"])
        self.assertEqual(resolution["sources"], ["1#a0", "1#a1", "2#a0", "2#a1"])
        self.assertEqual(accepted["V1"]["result"], "1#a1")
        self.assertEqual(gaps[0]["ids"], ["V1"])
        self.assertEqual(gaps[1]["next_action"], "additional search pending")
        retry = json.loads(self.h.llm.chat.call_args.args[0][1]["content"])
        self.assertEqual(retry["requirements"], {"2": "harms"})

    def test_separate_reports_abstain_only_on_unsolicited_pooling(self):
        self.h.cfg["separate_reports"] = True
        self.s.docs["2"]["title"] = "Pooled analysis of trial responses"
        self.h.llm.chat.return_value = (dict(rows=[]), {})
        ef.inspect(self.h, self.s, ["1#a1", "2#a1"], self.req, Mock(), {}, {})
        self.h.llm.chat.assert_called_once()
        self.assertEqual([e["stage"] for e in self.s.events], ["evidence_ids", "pool_abstention"])
        self.assertEqual(self.s.events[0]["sources"], ["1#a1"])
        self.assertEqual(self.s.events[1]["key"], "2")
        self.s.question = "What did the pooled analysis find?"
        ef.inspect(self.h, self.s, ["2#a1"], self.req, Mock(), {}, {})
        self.assertEqual(self.s.events[-1]["stage"], "evidence_ids")
        self.assertEqual(self.s.events[-1]["sources"], ["2#a1"])
