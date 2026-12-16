"""Fusion, candidate pool and per-round retrieval scores (fake indexes; no index files or LLM needed)."""
import unittest

from medharness.pipeline import Harness, State, candidate_pool, priors, rrf


class FakeIndex:
    def __init__(self, hits, by_pmid=None):
        self.hits, self.by_pmid = hits, by_pmid or {}

    def search(self, q, k=50, must=()):
        return self.hits.get(q, [])[:k]

    def get(self, field, value):
        return self.by_pmid.get(value)


def art(pmid):
    return dict(pmid=pmid, title=f"title {pmid}", abstract="", year=2020, pub_types=["Journal Article"])


CFG = dict(retrieval=dict(k_per_query=50, pmc_passages_per_query=30, docs=2, docs_per_round=1, exclude_retracted=True))


class FusionTests(unittest.TestCase):
    def test_each_ranking_uses_its_own_ranks(self):
        s = rrf([("pubmed", ["a", "b", "c"]), ("pmc", ["d", "a"])], k=60)
        self.assertAlmostEqual(s["d"], 1 / 61)  # the best full-text hit is not ranked behind the abstract list
        self.assertAlmostEqual(s["a"], 1 / 61 + 1 / 62)
        self.assertAlmostEqual(s["c"], 1 / 63)

    def test_duplicates_and_weights(self):
        s = rrf([("pmc", ["x", "x", "y"])], k=60, weights={"pmc": 2.0})
        self.assertAlmostEqual(s["x"], 2 / 61)
        self.assertAlmostEqual(s["y"], 2 / 62)

    def test_pool_quota_and_priors(self):
        docs = {k: dict(key=k, rounds={}) for k in "abcdef"}
        for k, v in dict(a=0.9, b=0.8, c=0.7, d=0.6).items():
            docs[k]["rounds"]["0"] = v
        for k, v in dict(e=0.02, b=0.015, f=0.01).items():  # a one-query action round: lower absolute scores
            docs[k]["rounds"]["1"] = v
        self.assertEqual([d["key"] for d in candidate_pool(docs, 2, first=3, per_round=2)], ["a", "b", "c", "e"])
        p = priors(docs)
        self.assertEqual((p["a"], p["e"]), (1.0, 1.0))
        self.assertAlmostEqual(p["b"], 0.8 / 0.9)

    def test_retrieve_rounds(self):
        h = Harness.__new__(Harness)
        h.cfg = CFG
        h.pubmed = FakeIndex({"q": [art("1"), art("2"), art("3")], "q2": [art("1"), art("2"), art("3")],
                              "facet": [art("7")]}, {"9": art("9")})
        h.pmc = FakeIndex({"q": [dict(pid="PMC9.p1", pmcid="PMC9", pmid="9", section="Results", kind="p", text="x")]})
        s = State("q1", "question", plan=dict(queries=["q", "q2"], facets=[], min_year=None))
        h.retrieve(s, ["q", "q2"], tag="initial")
        self.assertAlmostEqual(s.docs["9"]["rounds"]["0"], 1 / 61)  # was 1 / 64: appended after 3 abstract hits
        self.assertIn("PMC9.p1", s.docs["9"]["passages"])
        h.retrieve(s, ["facet"], tag="SEARCH_FACET")
        self.assertEqual(s.docs["7"]["rounds"], {"1": 1 / 61})
        self.assertNotIn("7", sorted(s.docs, key=lambda k: -s.docs[k]["rrf"])[:3])  # a global ranking buries it
        self.assertEqual([d["key"] for d in candidate_pool(s.docs, len(s.rounds), 2, 1)], ["1", "2", "7"])


if __name__ == "__main__":
    unittest.main()
