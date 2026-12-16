"""Offline tests for evidence selection, extraction fallback and v2 diagnosis."""
import unittest
from unittest.mock import Mock

from medharness.diagnose import match_stage, source_stage, split_changes
from medharness.intervals import check
from medharness.pipeline import Harness, State


class CheckTests(unittest.TestCase):
    def test_interval_repair_preserves_all_other_content(self):
        sentence = "A (95% CI: -0.15 to -1.00) and B (95% CI, 4-8%)."
        citations = ["A (95% CI, −1.00 to -0.15)", "B (4–8%, 95% CI)"]
        fixed, flags = check(sentence, citations)
        self.assertEqual(fixed, "A (95% CI: -1.00 to -0.15) and B (95% CI, 4-8%).")
        self.assertEqual([f["repaired"] for f in flags], [True])
        self.assertEqual(check(fixed, citations), (fixed, []))
        self.assertFalse(check("95% CI -0.20 to 0.20", ["95%CI = - 0.20-0.20"])[1])

    def test_interval_requires_level_scale_and_pair_in_single_citation(self):
        text = "95% CI 8 to 4"
        for source in [["95% CI 4 to 8%"], ["90% CI 4-8"], ["95% CI 4-6", "95% CI 6-8"], ["4-8"]]:
            result, flags = check(text, source)
            self.assertEqual(result, text)
            self.assertFalse(flags[0]["repaired"])
        self.assertEqual(check("95% CI 4-8", ["4-8"])[1][0]["problem"], "unmatched")

    def test_omit_only_unsupported_standalone_intervals(self):
        text = "RR 0.93 (95% CI: 0.76-1.13) and RR 2 (95% CI: 1-3)."
        result, alerts = check(text, ["RR 0.93; 0.76-1.13", "RR 2 (95% CI, 1-3)"], omit_unverified=True)
        self.assertEqual(result, "RR 0.93 and RR 2 (95% CI: 1-3).")
        self.assertTrue(alerts[0]["omitted"])
        embedded = "The 95% CI: 1 to 2 included unity."
        self.assertEqual(check(embedded, [], omit_unverified=True)[0], embedded)

    def test_stage_cannot_join_partial_claims_or_ignore_support(self):
        n = dict(id="n", key_elements=["treatment", "effect", "95% CI 4-8"])
        def claim(*gaps, supported=True):
            return dict(missing={"n": list(gaps)}, supported=supported)
        self.assertEqual(match_stage(n, [claim("e1"), claim("e2")]), "other")
        self.assertEqual(match_stage(n, [claim("e3", "entails")]), "interval")
        self.assertEqual(match_stage(n, [claim("entails")]), "entailment")
        self.assertEqual(match_stage(n, [claim("recheck: study")]), "recheck")
        self.assertEqual(match_stage(n, [claim(supported=False)]), "unsupported")
        self.assertEqual(match_stage(n, [claim()]), "covered")
        self.assertEqual(split_changes([dict(text="3.14")], [dict(sentence=1, text="3.")])[0]["omitted"], ["3.14"])

    def test_source_loss_requires_every_excerpt_part_in_its_article(self):
        f = dict(source_pmid="1", source_span="First sentence. Second sentence.")
        t = dict(docs={"1": {}}, events=[dict(stage="select", pool=["1"])],
                 spans={"a": dict(key="1", text="First sentence."), "b": dict(key="2", text="Second sentence.")},
                 answer=[dict(spans=["a"])], evidence=["a", "b"])
        self.assertEqual(source_stage(f, t), "selection")
        t["spans"]["b"]["key"] = "1"
        self.assertEqual(source_stage(f, t), "citation")
        t["answer"][0]["spans"].append("b")
        self.assertEqual(source_stage(f, t), "cited")

    def test_context_and_reader_fallback_keep_short_result_and_valid_ids(self):
        h = Harness.__new__(Harness)
        h.cfg = dict(select=dict(spans=4, max_per_doc=4, context_docs=1), retrieval=dict(docs=1),
                     reader=dict(max_findings=2), compose=dict(precise=True, min_sentences=1, max_sentences=2))
        result = "Harm was rare in both treatment arms."
        doc = h._doc(dict(pmid="p", title="A systematic review of therapy for asthma",
                          abstract="Asthma therapy improves symptoms in children.\n" + result))
        doc.update(rounds={"0": 1}, passages={"pmc": dict(text=result, section="Results")})
        s = State("q", "Asthma", docs={"p": doc}, rounds=[{}], plan=dict(facets=[], queries=[]))
        h.select(s)
        self.assertEqual(s.evidence, ["p#a0", "p#a1"])
        h.llm = Mock()
        h.llm.chat.side_effect = [RuntimeError("reader unavailable"),
                                  (dict(sentences=[dict(text=result, evidence=["E2"])]),
                                   dict(prompt=30, completion=10, seconds=1))]
        h.compose(s)
        self.assertTrue(s.events[-2]["fallback"])
        self.assertEqual(s.answer[0]["spans"], ["p#a1"])
        schema = h.llm.chat.call_args.args[1]
        self.assertEqual(schema["properties"]["sentences"]["items"]["properties"]["evidence"]["items"]["enum"],
                         ["E1", "E2"])

    def test_bracketed_abbreviation_in_trial_abstracts(self):
        text = "95% CI, -0.001 to 0.03"
        src = "95% confidence interval [CI], -0.001 to 0.03"
        self.assertEqual(check(text, [src]), (text, []))
        self.assertTrue(check(text, [src.replace("95%", "90%")])[1])

    def test_interval_shorthand_requires_adjacent_estimate_and_bounds(self):
        for src, interval in [
            ("MD (95% CI): -4.4 (-5.3, -3.5) points", "95% CI -5.3 to -3.5"),
            ("difference (95% CI) of 35 ml (-103.77 to 33.77)", "95% CI -103.77 to 33.77"),
        ]:
            self.assertEqual(check(interval, [src]), (interval, []))
            self.assertTrue(check(interval, [src.replace("95%", "90%")])[1])
        self.assertTrue(check("95% CI 4-8", ["MD (95% CI): 5 and RR: 6 (4, 8)"])[1])

    def test_unmarked_interval_in_combined_parenthesis_keeps_point_estimate(self):
        text = "Treatment (RR 0.93; 95% CI: 0.76 to 1.13)."
        src = ["RR 0.93; 0.76-1.13"]
        fixed, flags = check(text, src, omit_unverified=True)
        self.assertEqual(fixed, "Treatment (RR 0.93).")
        self.assertTrue(flags[0]["omitted"])
        self.assertEqual(check(text, src)[0], text)
        self.assertEqual(check(text, [text], omit_unverified=True), (text, []))
