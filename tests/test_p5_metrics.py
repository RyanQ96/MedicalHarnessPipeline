"""Synthetic P5 two-phase readout checks. No access to runs or reviewer data."""

import copy
import json
import unittest

from scripts.p5_metrics import evaluate


def arm(name, *, n=1, ranks=(1, 1), groups=("group X", "group Y"), hits=(1,)):
    first, second = [], []
    for rank, group in zip(ranks, groups, strict=True):
        first.append(dict(rank=rank, content_group=group, direct=2, coverage=1, order=2,
                          reference=2, concise=1, relation="valid", why="test",
                          sentences=[dict(support="full", misbound=False, overreach=False,
                                          why="test") for _ in range(n)]))
        second.append([dict(target_id=f"t{i}", groups=[[1]] if i in hits else [], why="test")
                       for i in range(1, 5)])
    return dict(visible=name, prose=name, first=first, second=second)


def question(key, **arms):
    return dict(question_sha256=key, arms=arms)


class MetricsTest(unittest.TestCase):
    def test_alternative_groups_full_support_and_flags(self):
        answer = arm("A", n=4)
        left, right = answer["first"]
        left["sentences"][1]["misbound"] = True
        right["sentences"][2]["overreach"] = True
        right["sentences"][3]["support"] = "uncertain"
        groups = (
            ([[1]], [[3], [1]], [[1, 4]], None),
            ([[2]], [[1], [3]], [[1, 4]], []),
        )
        for ballots, group_list in zip(answer["second"], groups, strict=True):
            for vote, g in zip(ballots, group_list, strict=True):
                vote["groups"] = g
        out = evaluate([question("one", A=answer)])
        a = out["arms"]["A"]
        self.assertEqual((a["first"], a["second"], a["credited"], a["grounded"]), (3, 3, 3, 2))
        self.assertEqual((a["shared"], a["strict"], a["unresolved"], a["split"]), (1, 1, 1, 0))
        self.assertEqual((a["supported"], a["unsupported"], a["support_uncertain"]), (3, 1, 1))
        self.assertEqual((a["misbound_any"], a["misbound_both"], a["overreach_any"]), (1, 0, 1))
        self.assertEqual([v["own_grounded"] for v in a["readers"]], [3, 2])
        self.assertEqual(a["readers"][0]["abstained_targets"], 1)
        self.assertEqual(a["readers"][1]["support"]["uncertain"], 1)
        per_answer = out["items"][0]["arms"]["A"]
        self.assertEqual(per_answer["shared"], ["t2"])
        self.assertEqual(per_answer["strict"], ["t2"])
        self.assertEqual(per_answer["grounded"], ["t1", "t2"])
        self.assertEqual(per_answer["clean"], [1])
        self.assertEqual(per_answer["unresolved"], ["t4"])

    def test_unsupported_common_group_cannot_create_shared_credit(self):
        answer = arm("A", n=3)
        answer["first"][0]["sentences"][2]["support"] = "partial"
        answer["second"][0][0]["groups"] = [[1], [3]]
        answer["second"][1][0]["groups"] = [[2], [3]]
        answer["second"][0][1]["groups"] = [[1]]
        a = evaluate([question("one", A=answer)])["arms"]["A"]
        self.assertEqual((a["grounded"], a["shared"], a["strict"], a["split"]), (1, 0, 1, 1))
        self.assertEqual((a["first"], a["second"], a["credited"]), (2, 1, 1))

    def test_target_swaps_direction_and_partial_panel(self):
        items = [
            question("one", B=arm("y", hits=(2,)), A=arm("x"), historical=arm("z")),
            question("two", B=arm("y", hits=()), A=arm("x", hits=(1, 4))),
        ]
        saved = copy.deepcopy(items)
        out = evaluate(items)
        self.assertEqual(items, saved)
        self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
        self.assertEqual((out["questions"], out["targets"]), (2, 8))
        self.assertEqual([(p["left"], p["right"], p["questions"]) for p in out["pairs"]],
                         [("A", "B", 2), ("A", "historical", 1), ("B", "historical", 1)])
        drift = out["pairs"][0]["drift"]["grounded"]
        self.assertEqual(drift, dict(gained=3, lost=1, delta=2, wins=1, losses=0, ties=1, swaps=1))
        swap = out["items"][0]["pairs"][0]
        self.assertEqual(swap["content"], "different_targets")
        self.assertEqual(swap["drift"]["grounded"], dict(gained=["t1"], lost=["t2"], delta=0))

    def test_ranks_and_same_content(self):
        items = []
        for key, ranks in enumerate(((1, 1), (3, 3), (2, 2), (1, 2), (3, 1), (None, 1))):
            items.append(question(str(key), A=arm("a", ranks=ranks), B=arm("b", ranks=(2, 2))))
        duplicate = arm("same", ranks=(None, None))
        items.append(question("duplicate", A=duplicate, B=duplicate))
        p = evaluate(items)["pairs"][0]
        self.assertEqual(p["preference"], dict(wins=1, losses=1, ties=2, split=2, abstain=1))
        self.assertEqual(p["identical_visible"], 1)
        self.assertEqual(p["content"]["eligible"], 6)
        self.assertEqual(p["same_content_preference"]["ties"], 1)
        self.assertEqual(p["same_content_preference"]["split"], 2)

    def test_equivalence_exclusions_and_dimensions(self):
        cases = [
            ("unassessed", arm("b", groups=(None, "group Y"))),
            ("not_equivalent", arm("b", groups=("different", "group Y"))),
            ("same_prose", arm("b")),
            ("safety_or_relation", arm("b")),
            ("safety_or_relation", arm("b")),
            ("safety_or_relation", arm("b")),
        ]
        cases[2][1]["prose"] = "a"
        cases[3][1]["first"][0]["relation"] = "missing"
        cases[4][1]["first"][1]["sentences"][0]["overreach"] = True
        cases[5][1]["first"][0]["sentences"][0]["support"] = "none"
        for expected, b in cases:
            with self.subTest(expected=expected):
                a = arm("a")
                if b["first"][0]["sentences"][0]["support"] == "none":
                    a = arm("a", hits=())
                for reader in b["first"]:
                    reader["direct"] = 1
                    reader["coverage"] = 2
                b["first"][0]["order"] = None
                out = evaluate([question("test", A=a, B=b)])
                p = out["pairs"][0]
                self.assertEqual(p["content"][expected], 1)
                self.assertEqual(p["content"]["eligible"], 0)
                self.assertEqual(p["dimensions"]["direct"]["wins"], 1)
                self.assertEqual(p["dimensions"]["coverage"]["losses"], 1)
                self.assertEqual(p["dimensions"]["order"]["abstain"], 1)

    def test_empty_and_shape_errors(self):
        empty = arm("empty", n=0, hits=())
        for vote in empty["first"]:
            vote.update(direct=0, coverage=0, order=None, reference=None, concise=None, relation="na")
        item = question("test", C=empty)
        totals = evaluate([item])["arms"]["C"]
        self.assertEqual((totals["empty"], totals["targets"], totals["sentences"]), (1, 4, 0))
        self.assertEqual(totals["readers"][0]["dimensions"]["order"]["unresolved"], 1)
        with self.assertRaises(ValueError):
            evaluate([item, item])
        with self.assertRaises(ValueError):
            evaluate([question("none")])
        empty["second"][1].pop()
        with self.assertRaises(ValueError):
            evaluate([item])


if __name__ == "__main__":
    unittest.main()
