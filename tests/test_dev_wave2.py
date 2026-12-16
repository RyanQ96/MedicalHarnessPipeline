"""Sanity checks for the separate, review-derived second dev wave."""
import json
import re
import unittest
from pathlib import Path


EVAL = Path(__file__).resolve().parents[1] / "eval"


def read(name):
    return [json.loads(line) for line in (EVAL / name).read_text(encoding="utf-8").splitlines()]


class DevWave2Tests(unittest.TestCase):
    def test_separate_questions_and_new_sources(self):
        gold = read("dev_wave2_gold.jsonl")
        self.assertEqual(len(gold), 5)
        self.assertEqual(read("dev_wave2_questions.jsonl"),
                         [{"info_need_id": g["qid"], "info_need": g["question"]} for g in gold])
        earlier = read("dev_pilot_gold.jsonl") + read("demo_gold.jsonl")
        used = {pmid for g in earlier for pmid in g["pmids"]}
        for key in ("qid", "topic_family", "source_pmid"):
            values = {g[key] for g in gold}
            self.assertEqual(len(values), len(gold))
            self.assertTrue(values.isdisjoint(g.get(key) for g in earlier))
        for g in gold:
            self.assertEqual(g["split"], "dev_wave2")
            self.assertEqual(g["gold_status"], "provisional")
            self.assertIn(g["source_year"], (2025, 2026))
            self.assertNotIn(g["source_pmid"], used)
            self.assertNotIn(g["source_title"], g["question"])
            self.assertNotRegex(g["question"], r"\d")

    def test_reference_spans_and_estimates(self):
        for g in read("dev_wave2_gold.jsonl"):
            nuggets = g["nuggets"]
            self.assertEqual(g["pmids"], [g["source_pmid"]])
            self.assertTrue(g["source_scope"].strip())
            self.assertTrue(3 <= len(nuggets) <= 5)
            self.assertEqual(len({n["id"] for n in nuggets}), len(nuggets))
            for n in nuggets:
                with self.subTest(qid=g["qid"], nugget=n["id"]):
                    self.assertEqual(n["source_pmid"], g["source_pmid"])
                    self.assertTrue(n["source_span"].strip())
                    self.assertTrue(n["key_elements"] and all(k.strip() for k in n["key_elements"]))
                    # A hyphen between two numbers separates endpoints of a range.
                    number = r"(?<!\d)-?\d+(?:\.\d+)?"
                    text = " ".join([n["text"], *n["key_elements"]])
                    self.assertLessEqual(set(re.findall(number, text)), set(re.findall(number, n["source_span"])))
