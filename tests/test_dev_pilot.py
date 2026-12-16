"""Offline checks for the review-derived dev pilot, independent of local indexes."""
import json
import re
import unittest
from pathlib import Path


EVAL = Path(__file__).resolve().parents[1] / "eval"


def rows(filename):
    return [json.loads(line) for line in (EVAL / filename).read_text(encoding="utf-8").splitlines()]


class DevPilotTests(unittest.TestCase):
    def test_questions_keep_reference_data_separate(self):
        gold = rows("dev_pilot_gold.jsonl")
        questions = rows("dev_pilot_questions.jsonl")
        self.assertEqual(questions, [{"info_need_id": g["qid"], "info_need": g["question"]} for g in gold])
        self.assertEqual(len(gold), 3)
        for field in ("qid", "topic_family", "source_pmid"):
            self.assertEqual(len({g[field] for g in gold}), len(gold))
        demo_pmids = {p for d in rows("demo_gold.jsonl") for p in d["pmids"]}
        for g in gold:
            self.assertEqual(g["split"], "dev_pilot")
            self.assertEqual(g["gold_status"], "provisional")
            self.assertIn(g["source_year"], (2025, 2026))
            self.assertNotIn(g["source_pmid"], demo_pmids)
            self.assertNotIn(g["source_pmid"], g["question"])
            self.assertNotIn(g["source_title"], g["question"])
            self.assertNotRegex(g["question"], r"\d+\.\d+|%")

    def test_fact_provenance_and_numbers(self):
        for g in rows("dev_pilot_gold.jsonl"):
            nuggets = g["nuggets"]
            self.assertTrue(3 <= len(nuggets) <= 5)
            self.assertEqual(g["pmids"], [g["source_pmid"]])
            self.assertEqual(len({n["id"] for n in nuggets}), len(nuggets))
            self.assertTrue(g["source_scope"].strip())
            for n in nuggets:
                with self.subTest(question=g["qid"], nugget=n["id"]):
                    self.assertEqual(n["source_pmid"], g["source_pmid"])
                    self.assertTrue(n["source_span"].strip())
                    self.assertTrue(n["key_elements"])
                    self.assertTrue(all(e.strip() for e in n["key_elements"]))
                    numbers = r"\d+(?:\.\d+)?"
                    expected = set(re.findall(numbers, " ".join([n["text"], *n["key_elements"]])))
                    self.assertLessEqual(expected, set(re.findall(numbers, n["source_span"])))
