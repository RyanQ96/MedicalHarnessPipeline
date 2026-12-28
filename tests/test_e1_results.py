"""Release checks using only committed control and pooled count files."""

import unittest
from copy import deepcopy

from docs.v2.results.e1_cross28 import check
from scripts.e1_paths import structure


class ReleaseTest(unittest.TestCase):
    def test_release(self):
        tables = check.load()
        summary = check.combine(tables)
        paths = check.check_paths(summary)
        self.assertEqual(check.gate(summary), {"ir1": "clear", "judge3": "tie"})
        self.assertEqual(paths["e1"]["same_groups"], 58)
        self.assertEqual(paths["judge3"]["same_groups"], 61)
        self.assertEqual(summary["counts"]["ir1"]["P.FN"], 16)
        self.assertEqual(summary["counts"]["e1"]["exact"], 104)
        self.assertEqual(summary["counts"]["judge3"]["exact"], 104)

    def test_reconciles_paired_errors_and_gate(self):
        tables = check.load()
        wrong = deepcopy(tables["core"])
        wrong["changes"]["ir1"]["P.FN.fixed"] -= 1
        with self.assertRaisesRegex(ValueError, "matched transition mismatch"):
            check.check_section("core", wrong)
        pooled = check.combine(tables)
        pooled["changes"]["ir1"]["E.FP.added"] = 1
        self.assertIn("E.FP", check.gate(pooled)["ir1"])

    def test_different_justifications_can_share_a_binary_result(self):
        first = dict(
            P=[["a", "b"]], R={"a": [[1, 2], [3]]}, E=[{"1": "Start"}], C=[], X=[]
        )
        other = dict(first, P=[["b", "a"]], R={"a": [[3], [2, 1]]}, E=[{"1": "Longer"}])
        self.assertEqual(structure(first), structure(other))
        other["R"]["a"] = [[2], [3]]
        self.assertNotEqual(structure(first), structure(other))
