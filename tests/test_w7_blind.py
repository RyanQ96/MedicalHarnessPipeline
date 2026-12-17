import random
import unittest
from scripts.w7_blind import memberships, packet


class TestPackets(unittest.TestCase):
    def setUp(self):
        self.gold = dict(qid="q", question="?", nuggets=[dict(text="T")])
        self.t = dict(qid="q", question="?", answer=[dict(text="a", spans=["s"])],
                      spans={"s": dict(text="citation")})
        self.u = dict(self.t, answer=[dict(text="b", spans=["t"])], spans={"t": dict(text="citation")})

    def test_identical_answers_share_one_alias(self):
        doc, key = packet(self.gold, {"first": self.t, "second": self.t}, random.Random(1))
        self.assertEqual(key, {"A": ["first", "second"]})
        self.assertNotIn("first", str(doc))
        self.assertEqual(memberships(doc, [dict(groups=[[1]], why="ok")]), {"A": [True]})
        self.assertEqual(memberships(doc, [dict(groups=[], why="missing")]), {"A": [False]})

    def test_no_cross_answer_joins(self):
        doc, _ = packet(self.gold, {"x": self.t, "y": self.u}, random.Random(1))
        for groups in ([[1, 2]], [[True]], [[0]], [[3]], [[]], [[1, 1]]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                memberships(doc, [dict(groups=groups, why="ok")])
        with self.assertRaises(ValueError):
            memberships(doc, [])

    def test_changed_citation(self):
        other = dict(self.t, spans={"s": dict(text="different")})
        with self.assertRaises(ValueError):
            packet(self.gold, {"x": self.t, "y": other}, random.Random(1))


class TestComparison(unittest.TestCase):
    def test_exclude_individual_disputes_and_separate_reference_ties(self):
        from scripts.w7_compare import ARMS, REPEATS, counts

        rows = {arm+r: dict(ids={"x", "y", "z"}, both=set(), disputed={"z"},
                            v2={"z"}, semantic={"y"}, matcher=set())
                for group in ARMS for arm in group for r in REPEATS}
        rows["A"].update(both={"x"}, matcher={"x"}, semantic=set())
        result = counts(rows, {"x", "y"})
        self.assertEqual(result["v2"]["fp"], 0)
        self.assertEqual(result["v2"]["fn"], 1)
        self.assertEqual(result["v2"]["tied"], 3)
        self.assertEqual(result["semantic"]["opposite"], 3)
        self.assertEqual(result["matcher"]["same"], 3)
        self.assertEqual(result["matcher"]["blind_tie"], 24)
        self.assertEqual(result["matcher"]["abstain"], 21)
