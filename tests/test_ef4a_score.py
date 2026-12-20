"""Test the EF4A splitter and scorer with invented fixtures only."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import ef4a_score as ef


def encode(rows):
    return b"".join((json.dumps(row) + "\n").encode() for row in rows)


def case(i, category):
    return dict(id=f"fixture-{i}-{category}", group=str(i), focus=f"focus-{i}",
                category=category, expected=ef.TARGET[category], rationale="private",
                question=f"Question {i}?", result="Synthetic sentence.", context=[])


def prediction(row):
    value = row["expected"]
    return dict(id=row["id"], arms={a: dict(state=value, any=value == "MATCH", errors=0,
                                            tokens=23, extra="trace") for a in ef.ARMS})


class ScoreTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.data = [case(i, k) for i in range(12) for k in ef.TARGET]
        challenge = encode(self.data)
        (self.root / "challenge.jsonl").write_bytes(challenge)
        check = patch.object(ef, "CHALLENGE_SHA256", ef.digest(challenge))
        check.start()
        self.addCleanup(check.stop)
        self.pairs = [prediction(r) for r in reversed(self.data)]
        (self.root / "run").mkdir()
        self.out = self.root / "report"

    def test_projection_and_permutation(self):
        hashes = ef.prepare(self.root)
        self.assertEqual(hashes, ef.prepare(self.root, check=True))
        prompts = ef.records((self.root / "inputs.jsonl").read_bytes())
        labels = ef.records((self.root / "labels.jsonl").read_bytes())
        self.assertNotEqual(list(prompts), list(labels))
        self.assertEqual(set(prompts), set(labels))
        for r in self.data:
            key = r["id"]
            self.assertEqual(set(prompts[key]), set(ef.INPUT))
            self.assertEqual(set(labels[key]), set(ef.LABEL))
            self.assertEqual({**prompts[key], **labels[key]}, r)

    def test_challenge_digest_checked(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            ef.split(encode(self.data[:-1]))
        self.assertFalse((self.root / "inputs.jsonl").exists())

    def test_no_scoring_with_changed_inputs_or_labels(self):
        for name in ["inputs.jsonl", "labels.jsonl"]:
            ef.prepare(self.root)
            path = self.root / name
            orig = path.read_bytes()
            path.write_bytes(orig + b" ")
            with self.assertRaisesRegex(ValueError, "changed file"):
                ef.score(self.root, self.out)
            path.write_bytes(orig)
        self.assertFalse(self.out.exists())

    def test_identity_and_arm_contract(self):
        labels = ef.records(encode(self.data))
        with self.assertRaisesRegex(ValueError, "Case IDs"):
            ef.join(labels, ef.records(encode(self.pairs[:-1])))
        with self.assertRaisesRegex(ValueError, "duplicate case"):
            ef.records(encode(self.pairs + self.pairs[:1]))
        with self.assertRaisesRegex(ValueError, "Duplicate field"):
            ef.records(b'{"id":"first","id":"second"}')
        self.pairs[0]["arms"].pop("B")
        with self.assertRaisesRegex(ValueError, "exactly arms"):
            ef.join(labels, ef.records(encode(self.pairs)))
        for changes in (dict(any=1), dict(errors=-1), dict(state="OPEN"), dict(tokens=True)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                ef.validate_arm(dict(self.pairs[0]["arms"]["A"], **changes))

    def test_aggregate_and_sensitivity(self):
        ef.prepare(self.root)
        for gold, pred in zip(reversed(self.data), self.pairs, strict=True):
            if gold["category"] == "correct" and int(gold["group"]) < 2:
                pred["arms"]["A"].update(state="UNKNOWN", any=False, errors=2)
            if gold["category"] == "near" and int(gold["group"]) < 3:
                pred["arms"]["A"].update(state="UNKNOWN", any=True)
            if gold["group"] == "0" and gold["category"] != "correct":
                pred["arms"]["B"].update(state="MATCH", any=True)
        (self.root / "run/pairs.jsonl").write_bytes(encode(self.pairs))
        actual = ef.score(self.root, self.out)
        self.assertEqual(actual, ef.score(self.root, self.out, check=True))
        a, b = actual["A"], actual["B"]
        self.assertEqual(a["recall"], ef.ratio(10, 12))
        self.assertEqual(a["unknown"], ef.ratio(17, 36))
        self.assertEqual(a["mismatch_detection"], ef.ratio(9, 12))
        self.assertEqual(a["false_closure"], ef.ratio(0, 24))
        self.assertEqual(a["any_link"]["false_closure"], ef.ratio(3, 24))
        self.assertEqual((a["tokens"], a["errors"], a["invalid_cases"]), (36 * 23, 4, 2))
        self.assertTrue(a["synthetic_gate_passed"])
        self.assertFalse(b["synthetic_gate_passed"])
        self.assertEqual(b["wrong_binding"], ef.ratio(1, 12))
        self.assertEqual(b["missing_closure"], ef.ratio(1, 12))
        self.assertEqual(b["false_closure"], ef.ratio(2, 24))
        summary = json.loads((self.out / "summary.json").read_bytes())
        self.assertEqual(summary["by_focus"]["focus-0"]["B"]["wrong_binding"], ef.ratio(1, 1))
        results = self.out / "results.json"
        rows = json.loads(results.read_bytes())
        self.assertEqual(len(rows), 36)
        self.assertNotIn("extra", rows[0]["arms"]["A"])
        results.write_text("changed")
        with self.assertRaisesRegex(ValueError, "changed file"):
            ef.score(self.root, self.out, check=True)
