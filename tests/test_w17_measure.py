from copy import deepcopy
import unittest

from scripts.w17_measure import intact
from scripts.w17_page import paired


class PairTests(unittest.TestCase):
    def test_distinguish_a_missed_gain_and_an_actual_loss(self):
        q = {"arms": {a: {"votes": v} for a, v in {
            "A": [0, 2, 0, 0], "C": [2, 2, 0, 0], "D": [0, 1, 2, 0]}.items()}}
        self.assertEqual(paired(q, "D-C"),
                         dict(gained=1, lost=2, net=-1, missed=1, baseline_loss=1))

    def test_preserve_single_report_rows(self):
        upstream = dict(events=[dict(stage="plan")])
        early = dict(events=upstream["events"] + [dict(stage="compose")],
                     spans={"1": dict(key="a"), "2": dict(key="b")},
                     answer=[dict(spans=["1"]), dict(spans=["1", "2"])])
        b = deepcopy(early)
        b["events"].append(dict(stage="dependency_decision", index=2, removed=True))
        b["answer"].pop()
        intact(b, {"R": early}, upstream, "B")
        with self.assertRaises(ValueError):
            intact(dict(b, answer=[]), {"R": early}, upstream, "B")
        b["events"][-1]["index"] = 1
        with self.assertRaises(ValueError):
            intact(b, {"R": early}, upstream, "B")

    def test_changed_upstream_rejected(self):
        with self.assertRaises(ValueError):
            intact(dict(events=[dict(stage="compose")]), {}, dict(events=[dict(stage="select")]), "R")
