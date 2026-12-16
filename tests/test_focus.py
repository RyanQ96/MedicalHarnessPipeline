"""Boundary tests for the optional multi-paper workflow."""
import unittest
from unittest.mock import Mock, patch

from medharness import adaptive, focus
from medharness.pipeline import Harness, State


class FocusTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.llm = Mock()
        self.h.cfg = {"focus": {"max_sentences": 8, "max_chars": 512}, "compose": {"max_sentences": 5},
                      "verifier": {"base_url": "local", "model": "verifier"}, "retrieval": {}}
        self.h.pmc = None
        self.s = State("example", "What changes in response to therapy?",
                       plan={"queries": ["therapy effectiveness"], "facets": ["clinical benefit"]})

    def test_explicit_pooled_estimate_skips_deep_reader(self):
        self.s.question = "What was the pooled effect estimate?"
        with patch("medharness.adaptive.update") as light:
            focus.update(self.h, self.s)
            light.assert_called_once_with(self.h, self.s)
            self.h.llm.chat.assert_not_called()

    def test_failed_leads_keep_a_clinical_route_for_decision_question(self):
        self.s.question = "Does this intervention provide net benefit?"
        self.h.llm.chat.side_effect = RuntimeError("unavailable")
        kind, leads = focus.route(self.h, self.s)
        self.assertEqual((kind, leads), ("clinical", ["therapy effectiveness"]))

    def test_added_acronym_requires_matching_definition_and_overlap(self):
        self.s.question = "What are the adverse effects of intensive medical therapy?"
        self.s.docs = {"a": {"abstract": "Intensive medical therapy (IMT) and healthy controls (HCS)."}}
        self.assertEqual(focus.acronym_queries(self.s, [["a"]], ["ABC XYZ"]), ["ABC IMT", "XYZ IMT"])
        self.s.docs["a"]["abstract"] = "Intensive medical therapy (ITM) and distant medical work (DMW)"
        self.assertFalse(focus.acronym_queries(self.s, [["a"]], ["ABC XYZ"]))

    def test_bridge_search_applies_eligibility_and_year_filter(self):
        self.h.pubmed = Mock()
        self.h.pubmed.search.return_value = [
            dict(pmid="1", title="Retraction", abstract="Example", pub_types=["Retracted Publication"]),
            dict(pmid="2", title="Old", abstract="Example", year=2016),
            dict(pmid="3", title="Good", abstract="Example", year=2025),
        ]
        self.s.plan["min_year"] = 2025
        with patch("medharness.index.year_range") as year:
            keys, _ = focus.search(self.h, self.s, "clinical", [], {"recent_from": 2024, "titles": 5})
            year.assert_called_once_with(self.h.pubmed, 2025)
        self.assertEqual(keys, ["3"])
        self.assertEqual(set(self.s.docs), {"3"})

    def test_mismatched_ids_cannot_add_body(self):
        doc = self.h._doc(dict(pmid="1", pmcid="PMC1"))
        self.h.pmc = Mock()
        self.h.pmc._hits.return_value = [
            dict(pid="PMC1:1", pmcid="PMC1", pmid="2", text="Mismatched PubMed paper."),
            dict(pid="PMC2:2", pmcid="PMC2", pmid="1", text="Mismatched PMC article."),
            dict(pid="PMC1:3", pmcid="PMC1", pmid="1", text="Correct.")]
        focus._load_body(self.h, doc)
        self.assertEqual(list(doc["passages"]), ["PMC1:3"])

    def test_verification_and_composition_have_different_windows(self):
        self.s.docs["a"] = self.h._doc(dict(pmid="a", title="Trial title",
                                           abstract="There was no difference in mortality."))
        self.s.answer = [{"text": "Initial answer.", "spans": ["b#a0"]}]
        self.s.spans["b#a0"] = {"key": "b", "text": "First trial."}
        retained = focus.read_window(self.h, self.s, ["a"], "mechanism", {"max_chars": 120})
        self.assertEqual(retained, ["b#a0"])
        self.assertNotIn("b#a0", self.s.evidence)
        self.assertIn("a#a0", self.s.evidence)
        self.assertLessEqual(self.s.events[-1]["chars"], 120)

    def test_no_title_only_or_duplicate_output(self):
        self.s.docs["a"] = self.h._doc(dict(pmid="a", title="Trial report",
                                           abstract="No significant difference in mortality."))
        focus.read_window(self.h, self.s, ["a"], "clinical", {"max_chars": 200})
        fact = dict(text="No significant difference in mortality.", evidence=["E2", "E2"])
        self.h.llm.chat.return_value = (dict(sentences=[
            dict(text="Trial showed a marked difference.", evidence=["E1"]),
            dict(text="Trial reported a lower blood pressure.", evidence=["E9"]),
            fact, fact]), {})
        result = focus.compose(self.h, self.s, "clinical", {"max_sentences": 4})
        self.assertEqual(result, [dict(text=fact["text"], spans=["a#a0"])])

    def test_empty_proposal_preserves_draft_for_export(self):
        self.s.answer = [dict(text="Original finding.", spans=["old"])]
        self.s.spans["old"] = dict(key="a", view="abstract", text="Original finding.")
        with (patch("medharness.focus.route", return_value=("clinical", [])),
              patch("medharness.focus.search", return_value=([], [])),
              patch("medharness.focus.shortlist", return_value=[]),
              patch("medharness.focus.core", return_value=[])):
            focus.update(self.h, self.s)
        self.assertEqual(self.s.evidence, ["old"])
        self.assertEqual(self.s.answer[0]["text"], "Original finding.")
        self.assertTrue(self.s.events[-1]["kept_previous"])

    def test_ordered_revision_keeps_only_independently_verified_sentences(self):
        def check(_, s, item):
            ok = item["text"] != "Bad."
            verdict = dict(status="supported" if ok else "contradicted")
            return item if ok else None, [dict(usage=None, action="original", candidate=item, verdict=verdict)]
        self.s.answer = [{"text": x, "spans": [str(i)]}
                         for i, x in enumerate(["First.", "Bad.", "Third."])]
        with patch("medharness.adaptive.screen", check):
            adaptive.reconcile(self.h, self.s, [], preserve_order=True)
        self.assertEqual([x["text"] for x in self.s.answer], ["First.", "Third."])
        self.h.llm.chat.assert_not_called()


class ClinicalReviewTests(unittest.TestCase):
    def test_endpoints_require_a_specific_cause(self):
        from medharness.clinical import endpoints

        q = "Is treatment effective in adults with hepatic disease?"
        self.assertEqual(endpoints(q, "Hepatic mortality was lower."), {"hepatic"})
        self.assertFalse(endpoints(q, "Mortality was lower in hepatic disease."))
        self.assertFalse(endpoints(q, "All-cause mortality or renal death was lower."))

    def test_positive_and_negative_syntheses_have_equal_opportunity(self):
        from medharness.clinical import candidates

        s = State("example", "Does therapy improve net benefit in adults with hepatic disease?")
        for key, kind, text in [("p", "Meta-Analysis", "Hepatic mortality fell."),
                                ("n", "Systematic Review", "Hepatic mortality did not fall."),
                                ("x", "Case Reports", "Hepatic mortality fell.")]:
            s.docs[key] = dict(title=s.question, abstract=text, pub_types=[kind], rounds={"0": 1})
        self.assertEqual(set(candidates(s, 4)), {"p", "n"})

    def test_no_repeat_of_an_existing_outcome(self):
        from medharness.clinical import supplement

        h = Mock()
        s = State("example", "What is the net benefit?", answer=[dict(text="No mortality difference.")])
        supplement(h, s, {"reviews": 2})
        h.llm.chat.assert_not_called()
