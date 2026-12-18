import unittest

from medharness.pipeline import State
from medharness.scope_selection import select


def report(k, finding="improved mobility", year=2019):
    return dict(key=k, pmid=k, year=year, title="MOON exercise therapy for hip pain",
                abstract="Randomly assigned to exercise therapy for hip pain. RESULTS: " + finding,
                pub_types=["Randomized Controlled Trial"])


class ScopeSelectionTest(unittest.TestCase):
    def setUp(self):
        self.s = State("synthetic", "In the MOON trial of exercise therapy for hip pain, "
                       "what happened to mobility and sleep quality?",
                       plan={"facets": ["improved mobility", "sleep quality"]})
        self.old = [str(i) for i in range(8)]
        self.s.docs = {k: report(k) for k in self.old}
        self.s.events.append(dict(stage="report_merge", papers=self.old))

    def test_complement_and_homonym(self):
        self.s.docs["null"] = report("null", "no difference in sleep quality")
        self.s.docs["other"] = dict(report("other"), title="MOON trial of antibiotics",
                                    abstract="RESULTS: Patients in MOON recovered.")
        self.s.docs["review"] = dict(report("review"), pub_types=["Review"])
        self.s.events.append(dict(stage="report_check", key="7", accepted=True))
        keys = select(self.s, lambda d: True)
        self.assertEqual(len(keys), 8)
        self.assertEqual(set(keys) - set(self.old), {"null"})
        self.assertIn("7", keys)
        self.assertEqual(self.s.events[-1]["added"], ["null"])
        self.s.docs = dict(reversed(self.s.docs.items()))
        self.assertEqual(select(self.s, lambda d: True), keys)

    def test_year_filter_does_not_expand_budget(self):
        self.s.docs.update({str(i): report(str(i), year=2020) for i in range(8, 16)})
        keys = select(self.s, lambda d: d["year"] == 2020)
        self.assertEqual(len(keys), 3)
        self.assertTrue(set(keys).isdisjoint(self.old))
        event = self.s.events[-1]
        self.assertEqual(event["stage"], "scope_selection")
        self.assertEqual(event["before"], self.old)
        self.assertEqual(event["papers"], event["added"])
        self.assertEqual(select(self.s, lambda d: False), [])
