"""Verify the held-out question boundary and PubMed abstract anchors without generation."""
import hashlib
import json
import re
import unittest
from collections import Counter
from pathlib import Path

from medharness.corpus import sentences
from medharness.strict import rubric

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "eval"
INDEX = ROOT / "data/index/pubmed"


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def numbers(text):
    # The Lancet uses a middle dot in decimal values in the indexed abstract.
    return set(re.findall(r"(?<!\w)\d+(?:\.\d+)?(?!\w)", text.replace("·", ".")))


class W8HoldoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gold = rows(EVAL / "w8_holdout_gold.jsonl")

    def test_generation_receives_only_questions(self):
        questions = rows(EVAL / "w8_holdout_questions.jsonl")
        self.assertEqual(len(questions), 6)
        self.assertEqual(questions, [dict(info_need_id=g["qid"], info_need=g["question"]) for g in self.gold])
        for g in self.gold:
            q = g["question"]
            self.assertNotRegex(q, r"%|\d[.·]\d|NCT\d+|ISRCTN\d+|PMID")
            self.assertTrue(all(s["source_pmid"] not in q and s["source_title"] not in q for s in g["sources"]))
            self.assertTrue(all(n["text"] not in q and n["source_span"] not in q for n in g["nuggets"]))

    def test_disjoint_topics_and_papers(self):
        prior = [row for path in [EVAL / "demo_gold_v2.jsonl", *EVAL.glob("dev_*_gold.jsonl")]
                 for row in rows(path)]
        for field in ("qid", "question", "topic_family"):
            values = {g[field] for g in self.gold}
            self.assertEqual(len(values), len(self.gold))
            self.assertTrue(values.isdisjoint(row.get(field) for row in prior))
        pmids = {p for g in self.gold for p in g["pmids"]}
        self.assertEqual(len(pmids), 12)
        self.assertTrue(pmids.isdisjoint(p for g in prior for p in g["pmids"]))

    def test_targets_and_quantities(self):
        for g in self.gold:
            self.assertEqual(g["split"], "w8_holdout")
            self.assertEqual(g["gold_status"], "provisional")
            self.assertEqual(g["out_of_corpus_pmids"], [])
            self.assertEqual(list(rubric(g)), ["n1", "n2", "n3", "n4"])
            self.assertEqual(len(g["sources"]), 2)
            self.assertEqual(g["pmids"], [s["source_pmid"] for s in g["sources"]])
            sources = {s["source_pmid"]: s for s in g["sources"]}
            self.assertEqual(Counter(n["source_pmid"] for n in g["nuggets"]), {p: 2 for p in sources})
            for n in g["nuggets"]:
                with self.subTest(qid=g["qid"], nugget=n["id"]):
                    src = sources[n["source_pmid"]]
                    quotes = [n["source_span"], src["source_scope"], src.get("study_identifier_span", "")]
                    quoted = numbers(" ".join(quotes))
                    for text in [n["text"], *n["key_elements"]]:
                        self.assertLessEqual(numbers(text), quoted)
                    self.assertTrue(n["source_span_ids"])
                    self.assertTrue(src["scope_ids"])

    @unittest.skipUnless((INDEX / "meta.json").exists(), "Requires the local competition PubMed index")
    def test_local_index_and_every_quoted_span(self):
        from medharness.index import Index

        pubmed = Index(INDEX, ["title", "abstract"])
        for g in self.gold:
            for source in g["sources"]:
                pmid = source["source_pmid"]
                with self.subTest(qid=g["qid"], pmid=pmid):
                    doc = pubmed.get("pmid", pmid)
                    self.assertIsNotNone(doc)
                    self.assertEqual(doc["title"], source["source_title"])
                    self.assertEqual(doc["year"], source["source_year"])
                    self.assertEqual(doc["authors"][0], source["first_author"])
                    self.assertNotIn("Retracted Publication", doc["pub_types"])
                    abstract = doc["abstract"]
                    self.assertEqual(hashlib.sha256(abstract.encode()).hexdigest(), source["abstract_sha256"])
                    segments = sentences(abstract)
                    quoted = [(source["source_scope"], source["scope_ids"])]
                    if "study_identifier_span" in source:
                        quoted.append((source["study_identifier_span"], source["study_identifier_ids"]))
                    quoted.extend((n["source_span"], n["source_span_ids"])
                                  for n in g["nuggets"] if n["source_pmid"] == pmid)
                    for text, ids in quoted:
                        self.assertIn(text, abstract)
                        start = int(ids[0].split("#a")[1])
                        self.assertEqual(ids, [f"{pmid}#a{i}" for i in range(start, start + len(ids))])
                        self.assertEqual(segments[start:start+len(ids)], sentences(text))
