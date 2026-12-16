"""Check the provisional demo rubric without calling the judge or opening indexes."""
import unittest
from pathlib import Path

from medharness.evaluate import read_jsonl


EVAL = Path(__file__).resolve().parents[1] / "eval"


class DemoGoldTests(unittest.TestCase):
    def test_v2_extends_same_40_nuggets(self):
        rows = read_jsonl(EVAL / "demo_gold_v2.jsonl")
        self.assertEqual(sum(len(row["nuggets"]) for row in rows), 40)
        for row in rows:
            self.assertEqual(row.pop("gold_status"), "provisional")
            # A missing example report does not rule out equivalent support in the corpus.
            expected = ["35544666"] if row["qid"] == "PMT2_5" else []
            self.assertEqual(row.pop("out_of_corpus_pmids"), expected)
            for nugget in row["nuggets"]:
                with self.subTest(qid=row["qid"], nugget=nugget["id"]):
                    elements = nugget.pop("key_elements")
                    self.assertIsInstance(elements, list)
                    self.assertTrue(elements)
                    self.assertTrue(all(isinstance(e, str) and e.strip() for e in elements))
                    self.assertEqual(len(set(elements)), len(elements))
        self.assertEqual(rows, read_jsonl(EVAL / "demo_gold.jsonl"))
