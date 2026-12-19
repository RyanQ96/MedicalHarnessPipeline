"""Synthetic W15 returns. No reviewer files or contact information required."""
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts import w15_feedback as feedback
from scripts.w15_pilot import CHOICES, SCHEMA, build_key, digest


def case(number, task, **comparators):
    row = dict(case_id=f"R{number:02}", task=task, choices=CHOICES[task],
               prompt=dict(text=f"Private prompt {number}"))
    source = dict(question_id="example")
    if task == "preference":
        source["arms"] = dict(A="first", B="second")
    return dict(row, case_hash=digest(row), source=source, comparators=comparators)


def packet(cases):
    key = dict(schema=SCHEMA, cases=cases)
    return dict(key, packet_id=digest(key))


class FeedbackTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cases = [
            case(1, "support", screen="full", gate="partial"),
            case(2, "support", screen="partial"),
            case(3, "scope"),
            case(4, "preference"),
            case(5, "conflict", relation="consistent"),
            case(6, "coverage", consensus="covered"),
        ]
        self.key = self.root / "key.json"
        self.key.write_text(json.dumps(packet(self.cases)))
        self.output = self.root / "feedback.json"

    def row(self, reviewer=1, number=1, label="full", flagged=False):
        c = self.cases[number - 1]
        return dict(schema=SCHEMA, packet_id=packet(self.cases)["packet_id"],
                    case_id=c["case_id"], task=c["task"], case_hash=c["case_hash"],
                    reviewer_id=f"r{reviewer:016x}", label=label, flagged=flagged,
                    comment="Private review note.\nβ")

    def write(self, *rows, name="one"):
        path = self.root / (name + ".jsonl")
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return path

    def test_distinct_denominators_and_adjudication(self):
        a = self.write(self.row(), self.row(1, 2, "partial", True), self.row(1, 3, "in_scope"),
                       self.row(1, 4, "tie"), self.row(1, 5, "not_comparable"),
                       self.row(1, 6, "not_covered", True))
        b = self.write(self.row(2), self.row(2, 2, "unsure"), self.row(2, 3, "out_of_scope"),
                       self.row(2, 4, "tie"), self.row(2, 5, "unsure", True),
                       self.row(2, 6, "skip"), name="two")
        c = self.write(self.row(3, 4, "tie"), self.row(3, 3, "skip"), self.row(3, 1, "partial"),
                       name="three")
        result = feedback.report(self.key, [a, b, c])
        self.assertEqual(result, feedback.report(self.key, [b, c, a]))
        self.assertEqual(result["reviewers"], 3)
        tasks = result["tasks"]
        self.assertEqual(tasks["support"], dict(
            cases=2, cases_with_evaluable_ratings=1, evaluable=3, labels={"full": 2, "partial": 1},
            pending=1, skip=0, unsure=1, flagged=1, reviewer_pairs=dict(agree=1, n=3),
            comparators=dict(screen=dict(cases=2, agree=2, n=3), gate=dict(cases=1, agree=1, n=3))))
        self.assertEqual(tasks["scope"]["comparators"], {})
        self.assertEqual(tasks["scope"]["reviewer_pairs"], dict(agree=0, n=1))
        self.assertEqual(tasks["preference"]["reviewer_pairs"], dict(agree=3, n=3))
        self.assertEqual(tasks["conflict"]["labels"], dict(not_comparable=1))
        self.assertEqual(tasks["coverage"]["comparators"]["consensus"], dict(cases=1, n=0, agree=0))
        self.assertEqual(tasks["coverage"]["reviewer_pairs"], dict(agree=0, n=0))
        for t in tasks.values():
            self.assertEqual(sum(t[k] for k in ("pending", "skip", "unsure", "flagged", "evaluable")),
                             t["cases"] * result["reviewers"])
        queue = {row["case_id"]: row["reasons"] for row in result["adjudication"]}
        self.assertEqual(queue, {
            "R01": ["reviewer_disagreement", "disagreement_with_screen", "disagreement_with_gate"],
            "R02": ["flagged"], "R03": ["reviewer_disagreement"],
            "R05": ["flagged", "disagreement_with_relation"], "R06": ["flagged"],
        })
        self.assertNotIn("Private", json.dumps(result))
        self.assertNotIn(self.row()["reviewer_id"], json.dumps(result))

    def test_all_abstentions_on_the_generated_packet(self):
        key = build_key()
        self.key.write_text(json.dumps(key))
        self.cases = key["cases"]
        paths = [self.write(*(self.row(i, j, label) for j in range(1, len(self.cases) + 1)), name=label)
                 for i, label in enumerate(("skip", "unsure"), 1)]
        result = feedback.report(self.key, paths)
        self.assertEqual(result["packet_id"], key["packet_id"])
        self.assertEqual(result["adjudication"], [])
        self.assertEqual(set(result["tasks"]), set(CHOICES))
        for task in result["tasks"].values():
            self.assertEqual(task["evaluable"], 0)
            self.assertEqual(task["skip"], task["cases"])
            self.assertEqual(task["unsure"], task["cases"])
            self.assertEqual(task["reviewer_pairs"], dict(agree=0, n=0))
            self.assertTrue(all(c["n"] == 0 for c in task["comparators"].values()))

    def test_preference_decodes_case_order_before_counting(self):
        second = case(7, "preference")
        second["source"]["arms"] = dict(A="second", B="first")
        self.cases.append(second)
        self.key.write_text(json.dumps(packet(self.cases)))
        one = self.write(self.row(1, 4, "A"), self.row(1, 7, "B"))
        two = self.write(self.row(2, 4, "B"), self.row(2, 7, "both_poor"), name="two")
        result = feedback.report(self.key, [one, two])
        self.assertEqual(result["tasks"]["preference"]["labels"], dict(first=2, second=1, both_poor=1))
        second["source"]["arms"]["A"] = "first"
        with self.assertRaises(ValueError):
            feedback.index_cases(packet(self.cases))

    def test_reject_bad_exports(self):
        row = self.row()
        changes = [
            dict(schema="old"), dict(packet_id="0" * 64), dict(case_id="R99"),
            dict(case_id="R02"), dict(task="coverage"), dict(case_hash="0" * 64),
            dict(reviewer_id="someone"), dict(label="covered"), dict(label=True),
            dict(label=None), dict(flagged=0), dict(comment=[]), dict(comment="📝" * 251),
            dict(name="someone"),
        ]
        for change in changes:
            with self.subTest(change=change), self.assertRaises(ValueError):
                feedback.report(self.key, [self.write(dict(row, **change))])
        for rows in [[], [None], [{}], [row, row], [row, self.row(2, 2)]]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                feedback.report(self.key, [self.write(*rows)])
        path = self.write(row)
        for invalid in ["{", json.dumps(row)[:-1] + ', "label": "none"}']:
            path.write_text(invalid)
            with self.assertRaises(ValueError):
                feedback.report(self.key, [path])

    def test_reject_duplicate_reviewers_even_for_disjoint_cases(self):
        a, b = self.write(self.row()), self.write(self.row(1, 2), name="two")
        for paths in [[], [a, a], [a, b]]:
            with self.assertRaises(ValueError):
                feedback.report(self.key, paths)

    def test_reject_bad_keys_before_ingesting(self):
        row = self.cases[0]
        key = packet([row])
        for broken in [dict(key, schema="old"), dict(key, packet_id="0" * 64), packet([]),
                       packet([row, row]), packet([dict(row, prompt="edited")]),
                       packet([dict(row, choices=["other"])]),
                       packet([dict(row, comparators=dict(screen="unsure"))]),
                       packet([dict(row, comparators=dict(screen="covered"))])]:
            with self.assertRaises(ValueError):
                feedback.index_cases(broken)

    def test_cli_writes_private_report_only_after_validation(self):
        one = self.write(self.row())
        args = list(map(str, ["--key", self.key, "--out", self.output, one]))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            feedback.main(args + [str(one)])
        self.assertFalse(self.output.exists())
        feedback.main(args)
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        content = self.output.read_text()
        self.assertEqual(json.loads(content), feedback.report(self.key, [one]))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            feedback.main(args)
        self.assertEqual(self.output.read_text(), content)


if __name__ == "__main__":
    unittest.main()
