"""Offline checks for the W6 retrospective. No GPU or local index needed."""
import csv
import unittest
from collections import Counter
from pathlib import Path

from medharness.evaluate import read_jsonl
from scripts.fact_losses import losses, together


class FactLossTests(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="1.1", need="A1 A2", draft="full", basis="full", reads="FF")
        self.sources = {s: dict(retrieved=True, cached=True, initial=False, focus=True, core=True)
                        for s in ["a", "b"]}
        self.selected = ["A1", "A2"]
        self.decisions = {key: dict(result={"text": "ok"}) for key in self.selected}

    def stage(self, hit=False):
        return losses(self.row, [["a", "b"]], self.sources, self.decisions, self.selected, hit)

    def test_alternate_group_and_empty_source(self):
        self.assertTrue(together([["a", "b"], ["c"]], {"c"}.__contains__))
        self.assertFalse(together([["a", "b"], ["c"]], {"a"}.__contains__))
        self.assertFalse(together([[]], lambda x: True))

    def test_intermediate_and_separate_windows_do_not_count(self):
        self.sources["a"].update(middle=True, initial=True, focus=False)
        self.sources["b"].update(middle=True)
        self.assertEqual(self.stage(), "within")
        self.sources["a"]["core"] = False
        self.assertEqual(self.stage(), "papers")
        self.sources["a"]["cached"] = False
        self.assertEqual(self.stage(), "passage")
        self.sources["a"]["retrieved"] = False
        self.assertEqual(self.stage(), "retrieval")
        self.row["basis"] = "partial"
        self.assertEqual(self.stage(), "uncertain")

    def test_repair_and_downstream_decisions(self):
        self.assertEqual(self.stage(True), "hit")
        self.row["draft"] = "extra"
        self.assertEqual(self.stage(), "judge")
        self.selected.pop()
        self.assertEqual(self.stage(), "editor")
        self.decisions["A2"]["result"] = None
        self.assertEqual(self.stage(), "scope")
        self.row["draft"] = "full"
        self.assertEqual(self.stage(), "verifier")
        self.row["draft"] = "gap"
        self.assertEqual(self.stage(), "writer")

    def test_annotation_keys_and_blind_reviews(self):
        with Path("docs/results/2026-12-17-w6-trace.tsv").open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        ids = [g["qid"].split("_")[-1] + "." + n["id"][1:]
               for g in read_jsonl("eval/demo_gold_v2.jsonl") for n in g["nuggets"]]
        self.assertEqual([r["id"] for r in rows], ids)
        self.assertEqual(Counter(r["basis"] for r in rows), dict(full=27, partial=3, unknown=10))
        self.assertEqual(sum(r["reads"] == "FF" for r in rows), 8)
        for r in rows:
            if r["draft"] != "gap":
                self.assertLessEqual(set(r["need"].split()), set(r["candidates"].split()))
                self.assertNotEqual(r["need"], "-")
            self.assertRegex(r["reads"], r"^[FPM]{2}$")
