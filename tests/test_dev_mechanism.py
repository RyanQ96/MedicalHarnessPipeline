"""Checks for the development questions built from primary experimental studies."""
import json
import unittest
from pathlib import Path


EVAL = Path(__file__).resolve().parents[1] / "eval"


def load(name):
    return [json.loads(line) for line in (EVAL / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]


class MechanismDataTests(unittest.TestCase):
    def test_question_isolation(self):
        gold = load("dev_mechanism_gold")
        self.assertEqual(load("dev_mechanism_questions"),
                         [{"info_need_id": g["qid"], "info_need": g["question"]} for g in gold])
        earlier = load("demo_gold") + load("dev_pilot_gold") + load("dev_wave2_gold")
        for field in ("qid", "topic_family", "source_pmid"):
            keys = {g[field] for g in gold}
            self.assertEqual(len(keys), 4)
            self.assertTrue(keys.isdisjoint(g.get(field) for g in earlier))
        seen = {pmid for g in earlier for pmid in g["pmids"]}
        for g in gold:
            self.assertEqual(g["split"], "dev_mechanism")
            self.assertEqual(g["gold_status"], "provisional")
            self.assertNotIn(g["source_pmid"], seen)
            self.assertNotIn(g["source_pmid"], g["question"])
            self.assertNotIn(g["source_title"], g["question"])
            self.assertRegex(g["question"], r"^(How|What) .*\?$")

    def test_fact_provenance(self):
        for g in load("dev_mechanism_gold"):
            self.assertIn(g["source_year"], (2025, 2026))
            self.assertTrue(g["source_scope"].strip())
            self.assertEqual(g["pmids"], [g["source_pmid"]])
            facts = g["nuggets"]
            self.assertTrue(3 <= len(facts) <= 5)
            self.assertEqual(len({n["id"] for n in facts}), len(facts))
            for n in facts:
                with self.subTest(qid=g["qid"], nugget=n["id"]):
                    self.assertEqual(n["source_pmid"], g["source_pmid"])
                    self.assertTrue(n["source_span"].strip())
                    self.assertNotIn(n["text"], g["question"])
                    self.assertTrue(n["key_elements"] and all(e.strip() for e in n["key_elements"]))
