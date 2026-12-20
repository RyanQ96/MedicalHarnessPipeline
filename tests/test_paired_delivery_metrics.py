"""Synthetic paired ballots only. No archived outputs or reader files."""

import unittest
from copy import deepcopy

from scripts.p5_metrics import DIMENSIONS, TARGETS, evaluate
from scripts.paired_delivery_metrics import assess


class DeliveryMetricsTest(unittest.TestCase):
    def setUp(self):
        self.decoded = [dict(question_sha256=f"q{i}", arms={}) for i in range(6)]
        self.details = {item["question_sha256"]: {} for item in self.decoded}
        for i in range(6):
            for key in ("B0", "B1", "original"):
                self.put(i, key)

    def put(self, i, key, texts=("old",), ranks=(2, 2), hits=None, fallback=False):
        hits = ({0: [[1]]} if texts else {}) if hits is None else hits
        first = [dict(rank=rank, relation="na", why="", **dict.fromkeys(DIMENSIONS, 1),
                      sentences=[dict(support="full", misbound=False, overreach=False) for _ in texts])
                 for rank in ranks]
        reading = [dict(groups=hits.get(j, []), why="") for j in range(len(TARGETS))]
        self.decoded[i]["arms"][key] = dict(first=first, second=[deepcopy(reading) for _ in ranks],
                                             prose=str(texts), visible=str(texts))
        self.details[f"q{i}"][key] = dict(
            fallback=fallback, export_sha256=str(texts),
            sentences=[dict(text=t, missing_side_any=False, relation_error_any=False,
                            irrelevant_any=0, n_reports=1, n_links=1) for t in texts])

    def gain(self, i, key="B1", **kwargs):
        self.put(i, key, ("old", "new"), (1, 1), {0: [[1]], 1: [[2]]}, **kwargs)

    def report(self):
        return assess(evaluate(self.decoded), self.details)

    def test_aliases_and_changes(self):
        self.gain(0)
        self.details["q1"]["B1"]["export_sha256"] = "different metadata"
        report = self.report()
        self.assertEqual(report["targets"], 24)
        self.assertEqual(report["pairs"]["B0_vs_original"]["preference"]["ties"], 6)
        pair = report["pairs"]["B1_vs_original"]
        self.assertEqual((pair["export_changed"], pair["prose_changed"]), (2, 1))
        self.assertEqual((pair["gained"], pair["lost"], pair["retained"]), (1, 0, 6))
        self.assertEqual(pair["new_prose_gains"], [["q0", "t2"]])
        self.assertTrue(pair["replication_signal"])
        repair = report["pairs"]["B1_vs_B0"]
        self.assertEqual((repair["preference"]["wins"], repair["delta"]), (1, 1))
        self.assertNotIn("replication_signal", repair)

    def test_repair_oriented_to_b1_and_relative_prose(self):
        self.gain(0)
        self.put(0, "B0", ("new", "old"), (1, 1), {0: [[2]]})
        self.put(1, "B0", ("alternative",), (1, 1))
        pair = self.report()["pairs"]["B1_vs_B0"]
        self.assertEqual(pair["gained_ids"], [["q0", "t2"]])
        self.assertEqual(pair["new_prose_gains"], [])
        self.assertEqual(pair["preference"]["losses"], 1)
        self.assertEqual(pair["reader_preferences"][1]["losses"], 1)

    def test_joint_preference_and_split(self):
        self.gain(0)
        self.put(1, "B1", ("split",), (1, 3))
        self.put(2, "B1", ("loss",), (3, 3))
        self.put(3, "B1", ("abstain",), (None, 1))
        pair = self.report()["pairs"]["B1_vs_original"]
        self.assertEqual(pair["preference"], dict(wins=1, losses=1, ties=2, split=1, abstain=1))
        self.assertFalse(pair["criteria"]["preference"])
        self.assertFalse(pair["replication_signal"])

    def test_fallback_delivery_cannot_earn_credit(self):
        # A delivered fallback can beat the other Writer on a repair comparison.
        self.gain(0, fallback=True)
        report = self.report()
        self.assertEqual(report["arms"]["B1"]["fallback_ids"], ["q0"])
        for name in ("B1_vs_original", "B1_vs_B0"):
            pair = report["pairs"][name]
            self.assertEqual((pair["gained"], pair["qualifying_gained"]), (1, 0))
            self.assertEqual(pair["new_prose_gains"], [])
            self.assertEqual(pair["preference"]["wins"], 1)
            self.assertEqual(pair["qualifying_preference"]["wins"], 0)
            self.assertEqual(pair["qualifying_preference"]["fallback_wins"], 1)
        self.assertFalse(report["pairs"]["B1_vs_original"]["replication_signal"])

    def test_fallback_alias_ties_original_and_still_counts_in_repair(self):
        self.put(0, "B1", fallback=True)
        self.put(0, "B0", (), (3, 3))
        pairs = self.report()["pairs"]
        self.assertEqual(pairs["B1_vs_original"]["preference"]["ties"], 6)
        repair = pairs["B1_vs_B0"]
        self.assertEqual(repair["gained_ids"], [["q0", "t1"]])
        self.assertEqual(repair["qualifying_gained_ids"], [])
        self.assertEqual(repair["preference"]["wins"], 1)
        self.assertEqual(repair["qualifying_preference"]["wins"], 0)

    def test_no_increase_and_no_extra_gates(self):
        self.gain(0)
        for key in ("original", "B1"):
            self.put(1, key, ())
            self.details["q0"][key]["sentences"][0]["missing_side_any"] = True
            self.decoded[0]["arms"][key]["first"][0]["sentences"][0].update(
                misbound=True, overreach=True)
        self.details["q0"]["B1"]["sentences"][1].update(irrelevant_any=1, relation_error_any=True)
        self.assertTrue(self.report()["pairs"]["B1_vs_original"]["replication_signal"])

    def test_grounded_swap_fails_protection(self):
        self.put(0, "B0", ("new",), (1, 1), {1: [[1]]})
        pair = self.report()["pairs"]["B0_vs_original"]
        self.assertEqual(pair["delta"], 0)
        self.assertEqual(pair["lost_ids"], [["q0", "t1"]])
        self.assertEqual(pair["gained_ids"], [["q0", "t2"]])
        self.assertFalse(pair["criteria"]["protected"])
        self.assertFalse(pair["replication_signal"])

    def test_each_reader_must_need_new_text_in_every_supported_group(self):
        for i in (0, 1, 2):
            self.gain(i)
        self.decoded[0]["arms"]["B1"]["second"][1][1]["groups"].append([1])
        self.decoded[1]["arms"]["B1"]["second"][0][1]["groups"] = [[1, 2]]
        self.decoded[2]["arms"]["B1"]["first"][0]["sentences"][1]["support"] = "partial"
        pair = self.report()["pairs"]["B1_vs_original"]
        self.assertEqual(pair["gained_ids"], [["q0", "t2"], ["q1", "t2"]])
        self.assertEqual(pair["new_prose_gains"], [["q1", "t2"]])

    def test_harms_union_and_diagnostics(self):
        self.gain(0)
        self.put(1, "B1", ())
        first = self.decoded[0]["arms"]["B1"]["first"]
        first[0]["sentences"][0].update(misbound=True, overreach=True)
        first[1]["sentences"][0]["overreach"] = True
        first[1]["relation"] = "invalid"
        self.details["q0"]["B1"]["sentences"][0].update(
            missing_side_any=True, relation_error_any=True, irrelevant_any=2, n_links=3, n_reports=2)
        report = self.report()
        arm = report["arms"]["B1"]
        self.assertEqual((arm["irrelevant_links"], arm["cross_report"], arm["relation_error"]), (2, 1, 1))
        self.assertEqual(arm["relation_consensus"], {"na": 5, "split": 1})
        for field in ("empty", "misbound", "overreach", "missing_side"):
            self.assertEqual(arm[field], 1)
            self.assertFalse(report["pairs"]["B1_vs_original"]["criteria"][field])

    def test_incomplete_or_misaligned_input(self):
        stats = evaluate(self.decoded)
        with self.assertRaises(ValueError):
            assess(evaluate(self.decoded[:-1]), self.details)
        self.details["q1"]["B0"]["sentences"].clear()
        with self.assertRaises(ValueError):
            assess(stats, self.details)
        del self.details["q0"]["original"]
        with self.assertRaises(ValueError):
            assess(stats, self.details)
