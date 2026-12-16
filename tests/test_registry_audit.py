import unittest
from unittest.mock import Mock

from medharness.pipeline import Harness
from scripts import registry_audit as audit


def paper(key, abstract, title="Results", year=2020):
    return dict(pmid=key, title=title, abstract=abstract, year=year,
                pub_types=["Randomized Controlled Trial"])


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.cfg = dict(retrieval={})
        self.h.pubmed = Mock()

    def test_one_slot_does_not_increase_budget_or_duplicate_paper(self):
        self.assertEqual(audit.reserve(["a", "b", "c"], "d", 2), ["d", "a"])
        self.assertEqual(audit.reserve(["a", "b", "c"], "b", 2), ["b", "a"])
        self.assertEqual(audit.reserve(["a", "b", "c"], None, 2), ["a", "b"])

    def test_strict_graph_does_not_merge_all_name_mentions(self):
        docs = [
            paper("a", "TEST-HF (NCT00000001) enrolled adults."),
            paper("b", "The TEST-HF trial was registered as NCT00000001."),
            paper("c", "TEST-HF was registered as NCT00000002."),
            paper("d", "TEST-HF began. The registration was NCT00000001."),
            paper("e", "TEST-HF reviewed NCT00000001 and NCT00000002."),
            paper("f", "TEST-HF-2 was registered as NCT00000001."),
        ]
        links = audit.compare_links(self.h, [self.h._doc(d) for d in docs], "TEST-HF")
        self.assertEqual(links["named"], 5)
        self.assertEqual(set(links["mentions"]), set("abcd"))
        self.assertEqual(set(links["strict"]), set("abc"))
        self.assertEqual(links["links"], 1)
        self.assertEqual(links["different_codes"], 3)
        self.assertEqual(audit.vote(links["mentions"]), "NCT00000001")
        self.assertIsNone(audit.vote(dict(links["mentions"], x="NCT00000002")))

    def test_retrieval_and_excluding_the_target_from_votes(self):
        first = paper("a", "TEST-HF trial (NCT00000001). Results: adults enrolled.", year=2019)
        later = paper("b", first["abstract"])
        extra = paper("c", first["abstract"], year=2018)
        self.h.pubmed.search.side_effect = lambda q, k: [extra] if q == "NCT00000001" else [first, later]
        result, docs = audit.retrieve(self.h, "TEST-HF", "heart disease", 1)
        self.h.pubmed.get.assert_not_called()
        self.h.pubmed.get.return_value = extra
        row = audit.evaluate(self.h, result, docs, "c")
        self.assertFalse(row["hits"]["local_code"])
        self.assertTrue(row["hits"]["extra_code"])
        self.assertTrue(row["hits"]["bm25_registry"])
        self.assertEqual(audit.summarize([row])["other_vote"], 1)
        self.h.pubmed.get.return_value = first
        row = audit.evaluate(self.h, result, docs, "a")
        self.assertFalse(row["other_lead"])
        self.assertIsNone(row["other_scoped_code"])
