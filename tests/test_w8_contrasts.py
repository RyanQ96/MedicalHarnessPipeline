"""Authored synthetic contrasts for W8. These are premise checks, not medical claims."""
from collections import Counter, defaultdict
from pathlib import Path
import unittest

from medharness.evaluate import read_jsonl
from medharness.grounded_rank import passage_input, strings


EVAL = Path(__file__).resolve().parents[1] / "eval"


class W8ContrastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = read_jsonl(EVAL / "w8_contrasts.jsonl")

    def test_schema_and_prompt_isolation(self):
        schema = set(read_jsonl(EVAL / "alignment_transfer.jsonl")[0])
        for row in self.rows:
            with self.subTest(pair=row["pair_id"], positive=row["expected"]):
                self.assertEqual(set(row), schema)
                self.assertIs(type(row["expected"]), bool)
                self.assertTrue(strings([row[k] for k in ("pair_id", "category", "question", "nugget", "rationale")]))
                self.assertTrue(strings(row["atoms"]))
                self.assertEqual(row["optional"], [])
                passages = {str(i): text for i, text in enumerate(row["sentences"], 1)}
                self.assertGreaterEqual(len(passages), 2)
                self.assertEqual(passage_input(row["sentences"], row["nugget"]),
                                 dict(passages=passages, target=row["nugget"]))

    def test_each_pair_changes_one_passage_and_flips_support(self):
        pairs = defaultdict(list)
        for row in self.rows:
            pairs[row["pair_id"]].append(row)
        self.assertEqual(set(pairs), {f"W8C{i:02}" for i in range(1, 21)})
        self.assertEqual(Counter(rows[0]["expected"] for rows in pairs.values()), {True: 10, False: 10})
        for pair, rows in pairs.items():
            with self.subTest(pair=pair):
                self.assertEqual(Counter(r["expected"] for r in rows), {True: 1, False: 1})
                a, b = rows
                for key in ("category", "question", "nugget", "atoms", "optional"):
                    self.assertEqual(a[key], b[key])
                self.assertNotEqual(a["rationale"], b["rationale"])
                self.assertEqual(len(a["sentences"]), len(b["sentences"]))
                self.assertEqual(sum(x != y for x, y in zip(a["sentences"], b["sentences"])), 1)

    def test_distinct_from_prior_controls(self):
        earlier = [r for name in ("alignment_controls", "alignment_transfer", "judge_contrasts")
                   for r in read_jsonl(EVAL / f"{name}.jsonl")]
        for field in ("pair_id", "question", "nugget", "category"):
            current = {r[field] for r in self.rows}
            self.assertEqual(len(current), 20)
            if field != "category":
                self.assertTrue(current.isdisjoint(r[field] for r in earlier if field in r))
        self.assertEqual(len({tuple(r["sentences"]) for r in self.rows}), len(self.rows))
