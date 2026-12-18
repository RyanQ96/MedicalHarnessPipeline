"""Synthetic controls for the development-only supplement filter."""
import unittest

from scripts.w11_shadow import decision, replay


class ShadowTests(unittest.TestCase):
    def test_compound_name(self):
        for suffix in ("NORTH", "North", "II", "3:2"):
            with self.subTest(suffix=suffix):
                name = "XAVO " + suffix
                q = f"Compare {name} and PELI."
                self.assertEqual(decision(q, dict(name="XAVO"), {}), "partial_name")
                self.assertEqual(decision(q, dict(name=name), {}), "keep")
                self.assertEqual(decision(q, dict(name="PELI"), {}), "keep")

    def test_hyphenated_name(self):
        q = "What did XAVO-4 show?"
        self.assertEqual(decision(q, dict(name="XAVO"), {}), "missing_name")
        self.assertEqual(decision(q, dict(name="XAVO-4"), {}), "keep")

    def test_publication_dates(self):
        for phrase in ("original 2011 and 2013 reports", "papers published in 2011, 2013"):
            q = f"Compare XAVO and PELI in the {phrase}."
            for year in (2011, "2013"):
                self.assertEqual(decision(q, dict(name="PELI"), dict(year=year)), "keep")
            for year in (2012, None):
                self.assertEqual(decision(q, dict(name="PELI"), dict(year=year)), "report_year")

    def test_enrollment_year(self):
        q = "What did the XAVO trial report for participants enrolled in 2012?"
        self.assertEqual(decision(q, dict(name="XAVO"), dict(year=2016)), "keep")

    def test_only_recorded_additions(self):
        event = dict(stage="study_expand", added=["x", "p"],
                     reasons={"x": dict(name="XAVO"), "p": dict(name="PELI")})
        trace = dict(question="Compare XAVO EAST and PELI.", qid="example",
                     docs={"x": {}, "p": {}, "other": {}}, events=[dict(stage="plan"), event])
        self.assertEqual([r["decision"] for r in replay(trace)], ["partial_name", "keep"])


class ScopeTests(unittest.TestCase):
    def test_introducing_new_source(self):
        from scripts.w11_shadow import rollback
        fields = dict(docs={"a": {"year": 2011}, "b": {"year": 2019}},
                      spans={"p": {"key": "a"}, "q": {"key": "b"}})
        early = dict(answer=[dict(spans=["p"])], **fields)
        late = dict(answer=[dict(spans=["q"])], question="Use the 2011 safety studies.", **fields)
        self.assertTrue(rollback(early, late))
        self.assertFalse(rollback(late, late))
        late["question"] = "Describe the participants enrolled in 2011."
        self.assertFalse(rollback(early, late))
