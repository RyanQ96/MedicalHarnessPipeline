import json
import unittest

from scripts.p5_metrics import DIMENSIONS
from scripts.p7_metrics import contrasts


def _votes(support, groups=()):
    def vote():
        return dict(rank=1, relation="na", why="", **dict.fromkeys(DIMENSIONS, 1),
                    sentences=[dict(support=s, overreach=False, misbound=False) for s in support])

    return dict(first=[vote(), vote()], prose="fixture", visible="fixture",
                second=[[dict(groups=pair[i], why="") for pair in groups] +
                        [dict(groups=[], why="") for _ in range(4 - len(groups))] for i in range(2)])


def _fixture():
    raw = [dict(text="Same text.", source_ids=[f"S{i}"]) for i in range(1, 5)]
    groups = [([[1]], [[2]]), ([[1], [2]], [[4]]), ([[2]], [[2]]), ([[4]], [[4]])]
    arms, runs = {}, {}
    for name in "RAB":
        arms[name] = _votes(["full"] * 4, groups)
        runs[name] = dict(raw=raw, final_indices=[1, 2, 3, 4], post=raw)
        arms[name + "_post"] = arms[name]
    runs["A"] = dict(raw=raw, final_indices=[2, 4], post=[raw[1], raw[3]])
    arms["A_post"] = _votes(["full", "partial"], [([], []), ([], []), (None, [])])
    runs["B"] = dict(raw=raw, final_indices=[], post=[])
    arms["B_post"] = _votes([])
    return [dict(question_sha256="q", arms=arms)], {"q": runs}


class TestP7Metrics(unittest.TestCase):
    def test_stable_sparse_and_alternative_groups(self):
        report = contrasts(*_fixture())
        json.dumps(report, allow_nan=False)
        a = report["items"][0]["admission"]["A"]
        self.assertEqual(a["full_deleted"], [1, 3])
        self.assertEqual(a["full_to_not_full"], [4])
        self.assertEqual(a["breaks"]["t1"]["surviving"], [False, True])
        self.assertEqual(a["breaks"]["t2"]["still_full"], [True, False])
        self.assertEqual(a["breaks"]["t3"]["reason"], "group_drift")
        self.assertEqual(report["admission"]["A"]["breaks"],
                         dict(deleted_required=1, support_drift=2, group_drift=1))
        self.assertEqual(report["admission"]["B"]["breaks"]["deleted_required"], 4)
        self.assertEqual(report["admission"]["R"]["retained"], 4)

    def test_protected_and_tied_swap(self):
        decoded, runs = _fixture()
        arms = decoded[0]["arms"]
        yes, no = ([[1]], [[1]]), ([], [])
        arms["R_post"] = _votes(["full"] * 4, [yes, yes])
        arms["A_post"] = _votes(["full"] * 2, [yes, no, yes])
        runs["q"]["B"] = runs["q"]["R"]
        arms["B_post"] = _votes(["full"] * 4, [no, yes, yes])
        report = contrasts(decoded, runs)
        b = report["items"][0]["pairs"]
        self.assertEqual(b["B_post_vs_A_post"], dict(gained=["t2"], lost=["t1"], retained=["t3"], delta=0))
        self.assertEqual(b["A_post_vs_R_post"]["lost"], ["t2"])
        self.assertEqual(b["B_post_vs_R_post"]["lost"], ["t1"])
        self.assertEqual(report["pairs"]["B_post_vs_R_post"]["at_risk"], 2)

    def test_reject_misaligned_runs(self):
        for indices in ([1, 4], [4, 2], [2, 2], [True, 4], [2, 5], [2]):
            decoded, runs = _fixture()
            runs["q"]["A"]["final_indices"] = indices
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                contrasts(decoded, runs)
        decoded, runs = _fixture()
        with self.assertRaises(ValueError):
            contrasts(decoded, {})
        del runs["q"]["A"]
        with self.assertRaises(ValueError):
            contrasts(decoded, runs)
