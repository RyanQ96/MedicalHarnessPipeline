"""Synthetic same-panel tests for the second Writer repair."""

import unittest
from unittest.mock import patch

from scripts import comparison_gate as gate
from scripts import paired_delivery_metrics as delivery
from scripts.p5_metrics import DIMENSIONS, TARGETS, evaluate


class ComparisonGateTest(unittest.TestCase):
    def setUp(self):
        self.items = [dict(question_sha256=f"q{i}", arms={}) for i in range(6)]
        self.details = {item["question_sha256"]: {} for item in self.items}
        for i in range(6):
            for key in ("original", "B0", "B2"):
                self.put(i, key)
        self.put(0, "B0", "first draft", rank=1)
        self.put(0, "B2", "revised", hits=("t1", "t2"), rank=1)

    def put(self, i, key, text="old", hits=("t1",), rank=2, fallback=False):
        first = [dict(rank=rank, why="", relation="na", **dict.fromkeys(DIMENSIONS, 1),
                      sentences=[dict(support="full", misbound=False, overreach=False)])
                 for _ in range(2)]
        second = [[dict(groups=[[1]] if tid in hits else [], why="") for tid in TARGETS]
                  for _ in range(2)]
        self.items[i]["arms"][key] = dict(first=first, second=second, visible=text, prose=text)
        self.details[f"q{i}"][key] = dict(
            fallback=fallback, export_sha256=text,
            sentences=[dict(text=text, n_reports=1, n_links=1, irrelevant_any=0,
                            missing_side_any=False, relation_error_any=False)])

    def assess(self, witness="q0"):
        return gate.assess(evaluate(self.items), self.details, witness)

    def test_direct_ties_suffice_but_original_requires_a_win(self):
        decision = self.assess()
        self.assertEqual(set(decision["pairs"]), {"B0_vs_original", "B2_vs_original", "B2_vs_B0"})
        self.assertEqual(decision["pairs"]["B2_vs_B0"]["preference"]["ties"], 6)
        repair = decision["repair"]
        self.assertTrue(repair["replication_signal"])
        self.assertTrue(repair["manual_inspection_required"])
        self.assertEqual(repair["witness"]["grounded"], ["t1", "t2"])
        self.put(0, "original", rank=1)
        repair = self.assess()["repair"]
        self.assertTrue(repair["criteria"]["preference"])
        self.assertFalse(repair["criteria"]["original_screen"])
        self.assertFalse(repair["replication_signal"])

    def test_requires_registered_case_and_no_fallback(self):
        with self.assertRaises(ValueError):
            self.assess("absent")
        repair = self.assess("q1")["repair"]
        self.assertFalse(repair["criteria"]["witness_grounded"])
        self.assertFalse(repair["replication_signal"])
        self.put(0, "original", "revised", hits=("t1", "t2"), rank=1)
        self.put(0, "B2", "revised", hits=("t1", "t2"), rank=1, fallback=True)
        self.put(1, "B2", "new", hits=("t1", "t3"), rank=1)
        self.put(1, "B0", "first", rank=1)
        repair = self.assess()["repair"]
        self.assertTrue(repair["criteria"]["witness_grounded"])
        self.assertTrue(repair["criteria"]["original_screen"])
        self.assertFalse(repair["criteria"]["witness_no_fallback"])
        self.assertFalse(repair["replication_signal"])

    def test_strict_grounded_gain_and_protected_b0_targets(self):
        self.put(0, "B0", "first draft", hits=("t1", "t2"), rank=1)
        repair = self.assess()["repair"]
        self.assertTrue(repair["criteria"]["protected"])
        self.assertFalse(repair["criteria"]["gain_over_B0"])
        self.assertFalse(repair["replication_signal"])
        self.put(0, "B0", "first draft", hits=("t1", "t3"), rank=1)
        self.put(1, "B2", "new", hits=("t1", "t2"))
        decision = self.assess()
        self.assertEqual(decision["pairs"]["B2_vs_B0"]["lost_ids"], [["q0", "t3"]])
        self.assertTrue(decision["repair"]["criteria"]["gain_over_B0"])
        self.assertFalse(decision["repair"]["criteria"]["protected"])
        self.assertFalse(decision["repair"]["replication_signal"])

    def test_fallback_win_cannot_cancel_direct_loss(self):
        self.put(1, "B0", "winner", rank=1)
        self.put(2, "B0", "worse", rank=3)
        self.put(2, "B2", fallback=True)
        decision = self.assess()
        direct = decision["pairs"]["B2_vs_B0"]
        self.assertEqual(direct["preference"]["wins"], 1)
        self.assertEqual(direct["qualifying_preference"]["wins"], 0)
        self.assertEqual(direct["qualifying_preference"]["losses"], 1)
        self.assertFalse(decision["repair"]["criteria"]["preference"])
        self.assertFalse(decision["repair"]["replication_signal"])

    def test_harm_increase_over_b0_only(self):
        for key in ("original", "B2"):
            self.details["q0"][key]["sentences"][0]["missing_side_any"] = True
        repair = self.assess()["repair"]
        self.assertTrue(repair["criteria"]["original_screen"])
        self.assertFalse(repair["criteria"]["missing_side"])
        self.assertFalse(repair["replication_signal"])

    def test_wrong_panel(self):
        self.items[0]["arms"]["B1"] = self.items[0]["arms"].pop("B2")
        with self.assertRaises(ValueError):
            self.assess()

    def test_no_recursion_with_patched_reader_entry_point(self):
        with patch.object(delivery, "ARMS", gate.ARMS), patch.object(delivery, "PAIRS", gate.PAIRS), \
                patch.object(delivery, "assess", side_effect=AssertionError("recursive gate")):
            self.assertTrue(self.assess()["repair"]["replication_signal"])
