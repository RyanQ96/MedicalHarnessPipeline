import json
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

from medharness import grounded_rank as rank
from medharness.evaluate import digest, read_jsonl
from scripts import grounded_rank as runner
from scripts.rank_ablation import flatten, study_pairs

A = [dict(claim="One.", excerpts=["Only one."], ranking="hidden"),
     dict(claim="Two.", excerpts=["Only two."])]
B = [dict(claim="One.", excerpts=["Only one."])]


def response(**fields):
    return dict(reason="A reason", **fields), dict(finish="stop")


class GroundedRankTests(unittest.TestCase):
    def test_atomic_inventory_and_deletion_pairs(self):
        gold = runner.demo_gold()
        groups = runner.units(gold)
        self.assertEqual(sum(map(len, gold.values())), 40)
        self.assertEqual(sum(map(len, flatten(groups).values())), 75)
        self.assertEqual(len(list(runner.roundtrip(gold, groups))), 115)
        full = list(runner.drop_one(gold, groups))
        detail = list(runner.drop_one(gold, groups, individual=True))
        self.assertEqual(len(detail), 58)
        for parent, atom in zip(full, detail, strict=True):
            self.assertEqual(parent["id"], atom["id"])
            a, b = parent["payload"], atom["payload"]
            self.assertEqual(a["passages"], b["passages"])
            self.assertNotIn(b["target"], b["passages"].values())
            self.assertFalse(atom["expected"])
        self.assertEqual(groups["PMT2_5"]["n8"], [gold["PMT2_5"]["n8"]])
        self.assertFalse(any("transcriptional" in text for text in flatten(groups)["PMT2_4"].values()))

    def test_balanced_ranking_sets_and_masking(self):
        for f, n in [("alignment_ranking", 24), ("ranking_study_transfer", 16)]:
            items = list(runner.synthetic("eval/" + f + ".jsonl"))
            raw = read_jsonl("eval/" + f + ".jsonl")
            self.assertEqual(len(items), n)
            self.assertEqual(len({r["id"] for r in items}), n)
            wins = 4 if n == 24 else 2
            for category in {r["group"] for r in items}:
                sides = Counter(r["expected"] for r in items if r["group"] == category)
                self.assertEqual(sides, {"a": wins, "b": wins})
            for r, x in zip(items, raw, strict=True):
                if "study" in x:
                    self.assertIn(x["study"], x["question"])
                p = r["payload"]
                self.assertEqual(set(p), {"targets", "a", "b"})
                for s in p["a"] + p["b"]:
                    self.assertEqual(set(s), {"claim", "excerpts"})
                if r["group"] == "citation":
                    self.assertEqual([s["claim"] for s in p["a"]], [s["claim"] for s in p["b"]])
                self.assertNotEqual(p["a"], p["b"])
        self.assertEqual(len(list(study_pairs())), 24)

    def test_original_and_swapped_are_distinct(self):
        self.assertEqual(rank.direction("a", "b"), "a")
        self.assertEqual(rank.direction("b", "a"), "b")
        self.assertEqual(rank.direction("tie", "tie"), "tie")
        for x, y in [("a", "a"), ("b", "b"), ("a", "tie"), ("tie", "b")]:
            self.assertEqual(rank.direction(x, y), "unstable")
        self.assertNotIn("hidden", json.dumps(rank.pair_input(["T"], A, B)))
        with self.assertRaises(ValueError):
            rank.pair_input(["T", "T"], A, B)

    def test_bad_judgment_never_becomes_a_negative(self):
        m = Mock()
        bad = response(ids=[True], supported=True)
        m.chat.side_effect = [bad, response(ids=[2], supported=True), response(ids=[], supported=True)]
        with self.assertRaises(ValueError):
            rank.judge(m, rank.passage_input(["P"], "T"))
        m.chat.side_effect = [(None, dict(finish="length")), bad, response(ids=[1], supported=True)]
        r = rank.judge(m, rank.passage_input(["P"], "T"))
        self.assertTrue(r["supported"])
        self.assertEqual(r["retry"], 2)
        self.assertFalse(rank.judge(m, rank.passage_input([], "T"))["supported"])
        self.assertEqual(m.chat.call_count, 6)

    def test_scope_only_in_semantic_checks_and_filtered_ids_remap(self):
        observed = []
        def ask(task):
            observed.append(task)
            return dict(key=digest(task), supported=task["target"] != "One.", ids=[1])
        result = rank.on_answer(["Result."], A, ask, study="Vega", context="inline")
        self.assertEqual(observed[:2], [rank.passage_input(s["excerpts"], s["claim"]) for s in A])
        self.assertEqual(observed[-1]["passages"], {"1": "[Study: Vega] Two."})
        self.assertEqual(result["supported"], [2])
        self.assertEqual(result["credited"], [2])
        self.assertEqual(result["targets"][0]["sentences"], [2])
        self.assertAlmostEqual(result["proxy_f1"], 2 / 3)
        self.assertEqual(result["sentence_precision"], .5)

    def test_missing_or_conflicting_statements_cannot_pass_by_filtering(self):
        def ask(p):
            return dict(key=digest(p), supported=len(p["passages"]) == 1 and p["target"] != "One.", ids=[1])
        self.assertFalse(rank.on_answer(["Result."], A, ask)["targets"][0]["grounded"])
        self.assertEqual(rank.on_answer(["Result."], [], ask)["proxy_f1"], 0)
        self.assertEqual(rank.on_answer(["One."], B, ask)["credited"], [])

    def test_order_biased_ranking_abstains_even_if_scalar_prefers_a(self):
        def ask(p):
            if "targets" in p:
                return dict(key=digest(p), better="a")
            return dict(key=digest(p), supported=p["target"] != "Result." or len(p["passages"]) == 2, ids=[1])
        r = rank.assess(["Result."], A, B, ask)
        self.assertEqual((r["scalar"], r["direct"], r["consensus"]), ("a", "unstable", "abstain"))

    def test_cache_is_shared_only_for_identical_inputs_and_model(self):
        with tempfile.TemporaryDirectory() as temp:
            payload = rank.passage_input(["A"], "B")
            cfg = dict(base_url="unused", model="dummy")
            first = runner.CachedJudge(cfg, Path(temp))
            first.llm = Mock()
            first.llm.chat.return_value = response(ids=[1], supported=True)
            with ThreadPoolExecutor(5) as pool:
                values = list(pool.map(first, [payload] * 10))
            self.assertEqual(first.llm.chat.call_count, 1)
            self.assertEqual(runner.CachedJudge(cfg, Path(temp))(payload), values[0])
            other = runner.CachedJudge(dict(cfg, model="different"), Path(temp))
            other.llm = Mock()
            other.llm.chat.return_value = response(ids=[], supported=False)
            self.assertFalse(other(payload)["supported"])

    def test_study_context_cannot_upgrade_uncited_or_other_study_results(self):
        items = [
            dict(claim="Result 1", excerpts=["Vega data"]),
            dict(claim="Result 2", excerpts=["Vega-extended data", "Other study data"]),
            dict(claim="Result 3", excerpts=["Other study data"]),
            dict(claim="Result 4", excerpts=["SuperVega data"]),
            dict(claim="Result 5", excerpts=["Vega data"]),
        ]
        seen = []
        def ask(task):
            seen.append(task)
            return dict(key=digest(task), supported=task["target"] != "Result 5", ids=[1])
        rank.on_answer(["Result."], items, ask, study="Vega")
        self.assertTrue(all("implicit_study" not in t for t in seen))
        self.assertEqual(list(seen[-2]["passages"].values()),
                         ["[Study: Vega] Result 1", "Result 2", "Result 3", "Result 4", "Result 5"])
        self.assertEqual(len(seen[-1]["passages"]), 4)
        self.assertEqual(seen[0], rank.passage_input(["Vega data"], "Result 1"))
        seen.clear()
        rank.on_answer(["Result."], items, ask, study="Vega", context="separate")
        self.assertEqual(seen[-1]["implicit_study"], "Vega")
        self.assertNotIn("implicit_study", seen[0])

    def test_failed_citation_cannot_improve_a_wrong_target(self):
        def ask(p):
            if not p["passages"]:
                return dict(key=digest(p), supported=False, ids=[])
            return dict(key=digest(p), supported=True, ids=[1])
        r = rank.on_answer(["T"], [dict(claim="T", excerpts=[])], ask, study="Vega")
        self.assertEqual(r["supported"], [])
        self.assertTrue(r["targets"][0]["expressed"])
        self.assertFalse(r["targets"][0]["grounded"])
        self.assertEqual(r["proxy_f1"], 0)
