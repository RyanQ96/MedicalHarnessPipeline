import unittest
from unittest.mock import patch
from types import SimpleNamespace

from medharness import scope_synthesis as synth
from medharness.pipeline import State
from medharness.question_scope import years


class YearTests(unittest.TestCase):
    def test_report_year(self):
        self.assertEqual(years("Use the 2021 screening studies").allowed, (2021,))
        self.assertEqual(years("the original 2011 and 2019 reports").allowed, (2011, 2019))
        self.assertFalse(years("studies published in 2021").accepts({"year": 2022}))
        self.assertTrue(years("studies published since 2021").accepts({"year": 2022}))
        self.assertFalse(years("studies published after 2021").accepts({"year": 2021}))
        self.assertTrue(years("reports published between 2017 and 2021").accepts({"year": 2018}))
        self.assertFalse(years("reports published between 2017 and 2021").accepts({"year": 2015}))
        self.assertFalse(years("published in 2017 and 2021").accepts({"year": 2018}))
        self.assertFalse(years("reports published through 2019").accepts({"year": 2022}))
        self.assertFalse(years("the 2021 screening studies").accepts({"year": None}))

    def test_event_dates_are_not_report_dates(self):
        for q in ["followed since 2018", "events in 2020", "patients enrolled in 2017",
                  "compare 2019 participants", "participants followed from 2001 to 2014"]:
            self.assertTrue(years(q).accepts({"year": 2023}), q)


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.s = State("synthetic", "Compare the 2012 trials")
        self.s.docs = {k: dict(key=k, pmid=k, year=2012 if k != "3" else 2023,
                               title="Report " + k, abstract="Results") for k in "123"}
        self.pool = {}
        for k in self.s.docs:
            self.s.spans[k] = dict(key=k, text="Source " + k)
            self.pool["C"+k] = dict(text="Finding " + k, spans=[k])

    def test_reopen_previous_verified_finding(self):
        self.s.answer = [self.pool["C3"]]
        self.s.events = [dict(stage="study_merge", answer=[self.pool["C1"]]),
                         dict(stage="report_check", accepted=True, candidate=self.pool["C2"])]
        pool = synth.eligible_candidates(self.s, years(self.s.question).accepts)
        self.assertEqual(list(pool.values()), list(self.pool.values())[:2])

    def test_preserve_coverage(self):
        facets = [dict(ids=["C1", "C2"]), dict(ids=["C3"])]
        self.assertEqual(synth.preserve(["C2","C1","INVALID"], facets, self.pool, 2), ["C2","C3"])

    def test_shared_registry(self):
        a,b = self.pool["C1"], self.pool["C2"]
        self.assertTrue(synth.independent(self.s, a, b))
        self.assertFalse(synth.independent(self.s, a, a))
        for d in self.s.docs.values():
            d["abstract"] += " NCT12345678"
        self.assertFalse(synth.independent(self.s, a, b))

    def test_views(self):
        shared = (self.pool, {"1": dict(edges={"population": ["1"]})}, [])
        data = {v: synth.presentation(self.s, shared, v) for v in "RFTG"}
        for view in data.values():
            self.assertEqual(view["lines"], data["R"]["lines"])
            self.assertEqual(list(self.pool), list(view["candidates"]))
        self.assertNotIn("finding", data["R"]["candidates"]["C1"])
        self.assertIn("finding", data["F"]["candidates"]["C1"])
        self.assertEqual(data["T"]["candidates"]["C1"]["roles"]["population"], ["1"])
        self.assertIn(["C1", "population", "1"], data["G"]["edges"])

    @patch("medharness.scope_synthesis.LLM")
    def test_pair_guard(self, llm):
        h = SimpleNamespace(llm=None, cfg={"verifier": {}})
        proposal = dict(kind="mixed", left="C1", right="C2",
                        text="One trial showed a reduction while the other found no clear effect.")
        def run(proposed, accepted):
            with patch.object(synth, "_call", side_effect=[proposed, dict(supported=accepted)]) as check:
                row = synth.compare(h, self.s, self.pool)
                if check.call_count == 2:
                    args = check.call_args.args
                    self.assertNotIn("question", args[4])
                    self.assertEqual(args[4]["excerpts"], [["Source 1"], ["Source 2"]])
                return row
        self.assertIsNone(run(proposal, False))
        self.assertIsNone(run(dict(proposal, right="C1"), True))
        self.assertIsNone(run(dict(proposal, right="C9"), True))
        self.assertIsNone(run(dict(proposal, text="C1 had the opposite result compared to C2."), True))
        self.assertEqual(run(proposal, True)["spans"], ["1", "2"])
