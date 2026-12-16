"""Offline checks for the paired clinical and experimental development questions."""
import json
import re
import unittest
from collections import Counter
from pathlib import Path


def load_rows(name):
    path = Path(__file__).resolve().parents[1] / "eval" / f"{name}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class LinkedStudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gold = load_rows("dev_linked_gold")

    def test_writer_inputs(self):
        questions = load_rows("dev_linked_questions")
        self.assertEqual(len(questions), 4)
        self.assertEqual(questions, [
            {"info_need_id": g["qid"], "info_need": g["question"]} for g in self.gold
        ])
        for g in self.gold:
            question = g["question"].lower()
            # Allow digits in gene names, but no numerical results or PMIDs.
            self.assertNotRegex(question, r"(?<!\w)\d|%")
            for source in g["sources"]:
                # A drug and population can naturally reproduce a short title.
                # Reject title-only prompts and explicit source identifiers.
                self.assertNotEqual(source["source_title"].lower().rstrip(".?"), question.rstrip(".?"))
                self.assertNotIn(source["source_pmid"], question)
            for fact in g["nuggets"]:
                self.assertNotIn(fact["text"].lower().rstrip("."), question)

    def test_no_study_or_topic_reuse(self):
        prior = [
            row for split in ("demo", "dev_pilot", "dev_wave2", "dev_mechanism", "dev_multisource")
            for row in load_rows(f"{split}_gold")
        ]
        for field in ("qid", "topic_family"):
            values = {g[field] for g in self.gold}
            self.assertEqual(len(values), len(self.gold))
            self.assertTrue(values.isdisjoint(row.get(field) for row in prior))
        pmids = {p for g in self.gold for p in g["pmids"]}
        self.assertEqual(len(pmids), 8)
        self.assertTrue(pmids.isdisjoint(p for row in prior for p in row["pmids"]))

    def test_study_specific_evidence(self):
        for g in self.gold:
            self.assertEqual(g["split"], "dev_linked")
            self.assertEqual(g["gold_status"], "provisional")
            self.assertEqual(g["out_of_corpus_pmids"], [])
            self.assertEqual(len(g["pmids"]), 2)
            self.assertEqual(g["pmids"], [s["source_pmid"] for s in g["sources"]])
            self.assertTrue(all(s["source_scope"].strip() for s in g["sources"]))
            facts = g["nuggets"]
            counts = Counter(n["source_pmid"] for n in facts)
            self.assertEqual(set(counts), set(g["pmids"]))
            self.assertGreaterEqual(min(counts.values()), 2)
            self.assertEqual(len({n["id"] for n in facts}), len(facts))
            for n in facts:
                with self.subTest(question=g["qid"], fact=n["id"]):
                    self.assertTrue(n["source_span"].strip())
                    self.assertTrue(n["key_elements"] and all(k.strip() for k in n["key_elements"]))
                    # Check each clinical value against its own study excerpt.
                    numbers = r"\b\d+(?:\.\d+)?\b"
                    quoted = set(re.findall(numbers, n["source_span"]))
                    for claim in (n["text"], *n["key_elements"]):
                        self.assertFalse(set(re.findall(numbers, claim)) - quoted)
