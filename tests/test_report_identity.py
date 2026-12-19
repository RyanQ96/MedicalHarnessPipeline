"""Offline checks for the boundary between publication metadata and excerpt support."""
import json
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import claims, grounding, report_identity
from medharness.pipeline import Harness, State


def payload(call):
    return json.loads(call.args[0][1]["content"])


def verdict(status="supported"):
    return dict(status=status, issue="", repair=""), {}


class ReportIdentity(TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.cfg = dict(claim_verification=dict(workers=1), report_identity=dict(mode="preserve"))
        self.h.llm = Mock()
        self.verifier = Mock()
        self.s = State("q", "What was the response in the 2011 trial?")
        self.method = "The phase 3 trial enrolled adults with asthma."
        self.result = "At week 12, 87.7% responded."
        self.doc = dict(key="1", pmid="1", year=2011, abstract=self.method + " " + self.result)
        self.s.docs["1"] = self.doc
        self.methods, self.anchor = self.h.spans_of(self.doc)
        for span in (self.methods, self.anchor):
            self.s.spans[span["id"]] = span
            self.s.evidence.append(span["id"])
        self.body = "at week 12, 87.7% responded."
        self.row = dict(text="In the 2011 trial, " + self.body, spans=["1#a1"])
        self.descriptor = dict(unique=True, phrase="phase 3 trial in adults with asthma", lines=[1])

    def test_join_and_year_are_independent_of_question(self):
        def bind(spans):
            return report_identity.binding(self.s, self.row["text"], spans)

        self.assertEqual(bind([self.anchor])["status"], "match")
        other = dict(self.anchor, id="2#a1", key="2")
        self.assertEqual(bind([other, self.anchor])["status"], "unresolved")
        self.assertEqual(bind([dict(self.anchor, id="2#a1")])["status"], "unresolved")
        self.doc["pmid"] = "2"
        self.assertIsNone(bind([self.anchor])["publication"])
        self.doc["pmid"] = "1"
        self.doc.pop("year")
        self.assertEqual(bind([self.anchor])["status"], "unresolved")
        self.doc["year"] = 2012
        self.assertEqual(bind([self.anchor])["status"], "mismatch")

    def test_descriptor_needs_a_single_study_and_methods(self):
        for extra in (" NCT00000001 and NCT00000002.", " A pooled analysis of two trials."):
            self.doc["abstract"] = self.method + extra
            self.assertIsNone(report_identity.describe(self.h, self.s, "1"))
        self.doc["abstract"] = self.methods["text"] = "Methods used a North American strain."
        self.assertIsNone(report_identity.describe(self.h, self.s, "1"))
        self.h.llm.chat.assert_not_called()

    def test_methods_id_must_match_abstract_and_report_key(self):
        self.h.llm.chat.return_value = self.descriptor, {}
        self.s.evidence.clear()
        for sid in ("2#a0", "1#t"):
            self.s.spans[sid] = dict(self.methods, id=sid)
            self.s.evidence.append(sid)
        self.assertIsNone(report_identity.describe(self.h, self.s, "1"))
        self.h.llm.chat.assert_not_called()

    def test_descriptor_must_be_specific_and_cited(self):
        for change in (dict(lines=[]), dict(lines=[0]), dict(lines=[True]), dict(lines=[2]),
                       dict(unique=False), dict(phrase="randomized controlled trial"),
                       dict(phrase="2011 phase 3 trial"), dict(phrase="phase 3 trial in children"),
                       dict(phrase="phase 3 trial " * 8)):
            with self.subTest(change=change):
                self.assertIsNone(report_identity.validate(dict(self.descriptor, **change), [self.methods]))

    def test_repair_preserves_exact_body_and_adds_only_same_report_methods(self):
        self.s.spans["2#a0"] = dict(self.methods, key="2", id="2#a0", text="Children were enrolled.")
        self.s.evidence.insert(0, "2#a0")
        self.h.llm.chat.return_value = self.descriptor, {}
        self.verifier.chat.side_effect = [(dict(valid=True), {}), verdict()]
        with patch("medharness.result_memory.prepare", return_value={}), patch("medharness.readback.search") as read:
            answer = claims.check(self.h, self.s, {"A": self.row}, self.verifier)["A"]
        read.assert_not_called()
        self.assertEqual(payload(self.h.llm.chat.call_args), {"1": self.method})
        text = "In the phase 3 trial in adults with asthma, " + self.body
        self.assertEqual(answer, dict(text=text, spans=["1#a1", "1#a0"]))
        self.assertEqual(payload(self.verifier.chat.call_args_list[0])["original"], self.row["text"])
        self.assertEqual(payload(self.verifier.chat.call_args_list[1]),
                         dict(sentence=text, excerpts=[self.result, self.method]))

    def test_multiple_results_share_one_descriptor_without_changing_scientific_qualifiers(self):
        self.h.llm.chat.return_value = self.descriptor, {}
        second = dict(self.row, text="In the 2011 trial, fewer than 4% stopped early.")
        subgroup = dict(self.row, text="In the 2011 subgroup study, " + self.body)
        rows = dict(A=self.row, B=second, C=subgroup)
        contexts = report_identity.prepare(self.h, self.s, rows, {k: [self.anchor] for k in rows})
        self.h.llm.chat.assert_called_once()
        self.assertTrue(contexts["A"]["replacement"].endswith(self.body))
        self.assertTrue(contexts["B"]["replacement"].endswith("fewer than 4% stopped early."))
        self.assertNotIn("replacement", contexts["C"])

    def test_revision_and_independent_grounding_are_both_required(self):
        self.h.llm.chat.return_value = self.descriptor, {}
        context = report_identity.prepare(self.h, self.s, {"A": self.row}, {"A": [self.anchor]})["A"]
        for valid, status in ((False, "supported"), (True, "partial"), (True, "contradicted")):
            self.verifier.chat.reset_mock()
            self.verifier.chat.side_effect = [(dict(valid=valid), {}), verdict(status)]
            result, _ = claims._check_one(self.h, self.verifier, {}, self.row, [self.anchor], None, context)
            self.assertIsNone(result)
            self.assertEqual(self.verifier.chat.call_count, 1 + int(valid))

    def test_only_locator_gets_publication_and_year_cannot_bypass_guard(self):
        self.h.cfg["report_identity"]["mode"] = "metadata"
        self.h.llm.chat.return_value = dict(anchor=1, context=[], status="supported",
                                            narrower=self.result, missing=""), {}
        self.verifier.chat.side_effect = [(dict(valid=True), {}), verdict()]
        readback = dict(articles=[dict(key="1", spans=[self.methods])])
        with patch("medharness.result_memory.prepare", return_value={}), patch(
                "medharness.readback.search", return_value=readback):
            answer = claims.check(self.h, self.s, {"A": self.row}, self.verifier)["A"]
        self.assertEqual(payload(self.h.llm.chat.call_args)["publication"],
                         dict(pmid="1", indexed_report_year=2011))
        self.assertEqual(answer, dict(text=self.result, spans=["1#a1"]))
        self.assertEqual(payload(self.verifier.chat.call_args), dict(sentence=self.result, excerpts=[self.result]))
        event, = [e for e in self.s.events if e["stage"] == "locate_result"]
        self.assertIn("number", event["flags"])

    def test_matching_report_does_not_establish_enrollment_year_or_effect(self):
        context = report_identity.binding(self.s, self.row["text"], [self.anchor])
        for text in ("Enrollment started in 2011.", "At week 12, 88.7% responded."):
            result, _ = claims._check_one(self.h, self.verifier, {}, dict(self.row, text=text),
                                          [self.anchor], None, context)
            self.assertIsNone(result)
        self.verifier.chat.assert_not_called()

    def test_wrong_report_year_present_as_event_date_is_still_blocked(self):
        self.doc["year"] = 2012
        self.anchor["text"] = "Enrollment started in 2011. " + self.result
        context = report_identity.binding(self.s, self.row["text"], [self.anchor])
        self.assertEqual(claims._guard(self.row["text"], [self.anchor]), [])
        result, _ = claims._check_one(self.h, self.verifier, {}, self.row, [self.anchor], None, context)
        self.assertIsNone(result)
        self.verifier.chat.assert_not_called()

    def test_revision_cannot_promote_an_enrollment_year_to_an_unstated_report_label(self):
        self.anchor["text"] = "Enrollment started in 2008. " + self.result
        row = dict(self.row, text="In adults, " + self.body)
        contexts = report_identity.prepare(self.h, self.s, {"A": row}, {"A": [self.anchor]})
        proposal = "In the 2008 trial, " + self.body
        self.h.llm.chat.return_value = dict(anchor=1, context=[], status="missing",
                                            narrower=proposal, missing="adults"), {}
        self.verifier.chat.side_effect = [verdict("partial"), (dict(valid=True), {}), verdict()]
        result, _ = claims._check_one(self.h, self.verifier, {}, row, [self.anchor],
                                      [dict(key="1", spans=[])], contexts.get("A"))
        self.assertIsNone(result)
        self.assertEqual(self.verifier.chat.call_count, 1)

    def test_middle_dot_is_opt_in_for_percentages_only_and_verbatim_for_blind_check(self):
        other = "Age 8·5 years, 3·2 mg for 1·5 days, hazard ratio 0·6."
        self.assertEqual(grounding.percent_point(other), other)
        excerpt = "At week 12, 87·7% responded."
        line = dict(self.anchor, text=excerpt)
        self.assertIn("number", claims._guard(self.result, [line]))
        self.assertFalse(claims._guard(self.result, [line], percent_decimal=True))
        self.assertIn("number", claims._guard("88.7% responded.", [line], percent_decimal=True))
        self.verifier.chat.return_value = verdict()
        check, _ = grounding.verify(self.verifier, self.result, [excerpt], percent_decimal=True)
        self.assertEqual(check["status"], "supported")
        self.assertEqual(payload(self.verifier.chat.call_args)["excerpts"], [excerpt])

    def test_separate_publication_check_keeps_locator_blind(self):
        self.h.cfg["report_identity"]["mode"] = "attribution"
        self.h.llm.chat.return_value = dict(anchor=1, context=[], status="missing",
                                            narrower=self.result, missing="year"), {}
        self.verifier.chat.side_effect = [(dict(valid=True), {}), verdict()]
        with patch("medharness.result_memory.prepare", return_value={}), patch(
                "medharness.readback.search", return_value=dict(articles=[dict(key="1", spans=[])])):
            out = claims.check(self.h, self.s, {"A": self.row}, self.verifier)
        self.assertEqual(out["A"]["text"], self.result)
        self.assertEqual(set(payload(self.h.llm.chat.call_args)), {"claim", "lines"})
        link, = [e for e in self.s.events if e["stage"] == "report_binding"]
        self.assertEqual(link["status"], "match")

    def test_methods_replacement_is_tracked_and_does_not_need_readback(self):
        self.h.cfg["report_identity"]["mode"] = "methods"
        self.h.llm.chat.return_value = self.descriptor, {}
        self.verifier.chat.side_effect = [(dict(valid=True), {}), verdict()]
        with patch("medharness.result_memory.prepare", return_value={}), patch("medharness.readback.search") as read:
            claims.check(self.h, self.s, {"A": self.row}, self.verifier)
        self.assertEqual(self.s.events[-1]["action"], "identity")
        read.assert_not_called()
