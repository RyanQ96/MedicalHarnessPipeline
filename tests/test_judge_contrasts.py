"""Synthetic paired entailment controls. Expected labels are authored, not expert scores."""
import json
import unittest
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import Mock

from medharness import calibration
from medharness.evaluate import digest
from medharness.pilot import load


CASES = Path(__file__).resolve().parents[1] / "eval" / "judge_contrasts.jsonl"


class ContrastTests(unittest.TestCase):
    def test_balanced_pairs_change_only_the_premise(self):
        pairs = defaultdict(list)
        rows = load(CASES)
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertEqual(Counter(r["task"] for r in rows), {"match": 24, "support": 24})
        for row in rows:
            self.assertIs(type(row["expected"]), bool)
            other = row["nugget"] if row["task"] == "match" else sorted(row["excerpts"])
            self.assertEqual(row["id"], digest([row["task"], row["question"], row["claim"], other])[:20])
            pairs[row["pair_id"]].append(row)
        for pair_id, group in pairs.items():
            with self.subTest(pair=pair_id):
                self.assertEqual(Counter(r["expected"] for r in group), {True: 1, False: 1})
                a, b = group
                fields = ("claim", "nugget") if a["task"] == "match" else ("excerpts", "claim")
                premise, target = fields
                for key in ("task", "category", "question", target):
                    self.assertTrue(a[key])
                    self.assertEqual(a[key], b[key])
                self.assertNotEqual(a[premise], b[premise])

    def test_review_never_sends_answer_key_or_pair_metadata(self):
        for row in load(CASES):
            with self.subTest(uid=row["id"]):
                model = Mock()
                model.chat.return_value = (dict(focus="text", quote="", reason="", decision=False),
                                           {"finish": "stop"})
                calibration.review_one(model, row)
                sent = model.chat.call_args.args[0]
                self.assertEqual(sent[0], dict(role="system", content=calibration.RUBRIC))
                if row["task"] == "match":
                    data = dict(question=row["question"], premise=[row["claim"]], target=row["nugget"])
                else:
                    data = dict(premise=row["excerpts"], target=row["claim"])
                self.assertEqual(json.loads(sent[1]["content"]), data)
                self.assertEqual(len(sent), 2)

    def test_malformed_decision_is_not_a_negative_verdict(self):
        model = Mock()
        bad = (dict(decision="false"), {"finish": "stop"})
        truncated = (None, {"finish": "length"})
        for calls in ([bad], [truncated, truncated]):
            model.chat.side_effect = calls
            with self.assertRaisesRegex(ValueError, "Invalid review"):
                calibration.review_one(model, load(CASES)[0])
