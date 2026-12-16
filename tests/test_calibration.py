"""Probability sampling and blinding checks, no model or index required."""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

from medharness import calibration as audit
from medharness.evaluate import digest


def pairs():
    data = []
    for task, sizes in (("match", [5, 3, 20]), ("support", [20, 0, 1])):
        for group, size in enumerate(sizes):
            for i in range(size):
                uid = f"{task}-{group}-{i}"
                row = dict(id=uid, task=task, claim="example", decision=None)
                data.append((row, dict(id=uid, task=task, v2=group == 0, recheck=group == 1,
                                       sources=[{"qid": f"q{i}"}])))
    return data


class CalibrationTests(unittest.TestCase):
    def test_pair_identity_and_stale_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gold = dict(qid="q", question="Question", nuggets=[dict(id="n1", text="one")])
            (root / "gold").write_text(json.dumps(gold))
            runs = [root / "a", root / "b"]
            for i, run in enumerate(runs):
                (run / "judge_v2").mkdir(parents=True)
                answer = dict(metadata={"info_need_id": "q"}, references=[
                    dict(reference_id=k, ref_excerpt=str(k)) for k in [1, 2, 3]],
                    sentences=[{"s": dict(supported_citations=[1, 2] if not i else [2, 1])}])
                claim = dict(text="A  B" if i else "A B", sentence=1, nuggets=[], supported=True)
                cache = dict(claims=[claim], protocol="p", judge="j", answer_hash=digest(answer),
                             gold_hash=digest(gold))
                (run / "answers.jsonl").write_text(json.dumps(answer))
                path = run / "judge_v2/q.json"
                path.write_text(json.dumps(cache))
            pool = audit.population(runs, [root / "gold"])
            self.assertEqual(len(pool), 2)
            self.assertTrue(all(len(k["sources"]) == 2 for _, k in pool))
            self.assertIn(["1", "2"], [r.get("excerpts") for r, k in pool])
            claim["supported"] = False
            path.write_text(json.dumps(cache))
            with self.assertRaisesRegex(ValueError, "Conflicting v2"):
                audit.population(runs, [root / "gold"])
            path.write_text(json.dumps(dict(cache, answer_hash="stale")))
            with self.assertRaisesRegex(ValueError, "Stale"):
                audit.population(runs, [root / "gold"])

    def test_sample_weights_and_reproducibility(self):
        rows, keys = audit.sample(pairs(), match=14, support=5)
        self.assertEqual((rows, keys), audit.sample(reversed(pairs()), match=14, support=5))
        self.assertEqual(Counter((k["task"], k["stratum"]) for k in keys),
                         {("match", "yes"): 5, ("match", "veto"): 3, ("match", "no"): 6,
                          ("support", "yes"): 4, ("support", "no"): 1})
        self.assertAlmostEqual(sum(1 / k["probability"] for k in keys), len(pairs()))
        with self.assertRaises(ValueError):
            audit.sample(pairs(), match=2)

    def test_inverse_probability_and_incomplete_reviews(self):
        rows, keys = audit.sample(pairs(), match=14, support=5)
        reviews = [dict(id=k["id"], decision=True, anchored=True) for k in keys]
        report = audit.report(keys, reviews)
        self.assertEqual(report["match"]["precision"], 1)
        self.assertAlmostEqual(report["support"]["agreement"], 20 / 21)
        self.assertAlmostEqual(report["match"]["recall"], 5 / 28)
        self.assertEqual(report["match"]["finite_pool_95"]["precision"], [1, 1])
        batch = audit.triage(rows, keys, reviews)
        self.assertTrue(batch and all(r in rows and r["decision"] is None for r in batch))
        with self.assertRaises(ValueError):
            audit.report(keys, reviews[:-1])
        with self.assertRaises(ValueError):
            audit.report(keys, reviews + [reviews[0]])

    def test_exact_bounds(self):
        self.assertEqual(audit._count_interval(10, 10, 4, .05), (4, 4))
        # P(0 | K=4) = 6/252 < 2.5%, P(0 | K=3) = 21/252 > 2.5%.
        self.assertEqual(audit._count_interval(10, 5, 0, .05), (0, 3))
        self.assertEqual(audit._count_interval(10, 5, 5, .05), (7, 10))

    def test_masking_and_exact_quote_validation(self):
        row = dict(id="secret", task="support", claim="A", excerpts=["source A"],
                   question="secret question", v2=True, nugget="secret fact")
        model = Mock()
        result = dict(focus="A", decision=True, reason="text", quote="invented")
        model.chat.side_effect = [(None, {"finish": "length"}), (result, {"finish": "stop"})]
        review = audit.review_one(model, row)
        self.assertNotIn("secret", str(model.chat.call_args))
        self.assertNotIn("v2", str(model.chat.call_args))
        self.assertFalse(review["anchored"])
        self.assertEqual(review["quote"], "")
        self.assertTrue(review["decision"])
        model.chat.side_effect = [(dict(result, quote="A"), {"finish": "stop"})]
        self.assertTrue(audit.review_one(model, row)["anchored"])
