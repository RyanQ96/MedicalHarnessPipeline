"""Check two-source dev provenance independently of PubMed index access."""
import json
import unittest
from collections import Counter
from pathlib import Path


def dataset(name):
    path = Path(__file__).resolve().parents[1] / "eval" / (name + ".jsonl")
    return list(map(json.loads, path.read_text(encoding="utf-8").splitlines()))


class MultiSourceTests(unittest.TestCase):
    def test_fresh_topics_and_blinding(self):
        gold = dataset("dev_multisource_gold")
        self.assertEqual(len(gold), 4)
        self.assertEqual(dataset("dev_multisource_questions"),
                         [{"info_need_id": g["qid"], "info_need": g["question"]} for g in gold])
        previous = [g for name in ("demo", "dev_pilot", "dev_wave2", "dev_mechanism")
                    for g in dataset(name + "_gold")]
        for field in ("qid", "topic_family"):
            keys = {g[field] for g in gold}
            self.assertEqual(len(keys), len(gold))
            self.assertTrue(keys.isdisjoint(g.get(field) for g in previous))
        pmids = {p for g in gold for p in g["pmids"]}
        self.assertEqual(len(pmids), 8)
        self.assertTrue(pmids.isdisjoint(p for g in previous for p in g["pmids"]))
        for g in gold:
            self.assertNotRegex(g["question"], r"\d|%")
            for s in g["sources"]:
                self.assertNotIn(s["source_title"], g["question"])

    def test_both_sources_contribute(self):
        for g in dataset("dev_multisource_gold"):
            self.assertEqual(g["split"], "dev_multisource")
            self.assertEqual(g["gold_status"], "provisional")
            self.assertEqual(len(g["pmids"]), 2)
            self.assertEqual(g["pmids"], [s["source_pmid"] for s in g["sources"]])
            self.assertTrue(all(s["source_scope"].strip() for s in g["sources"]))
            counts = Counter(n["source_pmid"] for n in g["nuggets"])
            self.assertEqual(set(counts), set(g["pmids"]))
            self.assertGreaterEqual(min(counts.values()), 2)
            self.assertEqual(len({n["id"] for n in g["nuggets"]}), len(g["nuggets"]))
            for n in g["nuggets"]:
                with self.subTest(qid=g["qid"], nugget=n["id"]):
                    self.assertTrue(n["source_span"].strip())
                    self.assertTrue(n["key_elements"] and all(k.strip() for k in n["key_elements"]))
                    self.assertNotIn(n["text"], g["question"])
