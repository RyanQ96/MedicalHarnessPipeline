"""Release checks for the follow-up blind clinical cases."""

import json
import re
import tempfile
import unittest
from pathlib import Path

from scripts import w15_feedback, w15_pilot, w17_review


class FollowupReviewTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = w17_review.build_key()
        cls.cases = w15_feedback.index_cases(cls.key)

    def test_blind_form(self):
        html = w17_review.PAGE.read_text(encoding="utf8")
        self.assertEqual(html, w15_pilot.render(self.key))
        payload = json.loads(
            re.search(
                r'<script id="packet" type="application/json">(.*?)</script>', html
            ).group(1)
        )
        self.assertEqual(payload["packet_id"], self.key["packet_id"])
        self.assertEqual(list(self.cases), [f"R{n}" for n in range(21, 29)])
        self.assertEqual(len(payload["cases"]), 8)
        self.assertNotRegex(
            html,
            r"(?i)qwen|gpt-oss|W1[67]_EXT|comparators|sentence_screen|reader_1|generation_check",
        )
        for row in payload["cases"]:
            private = self.cases[row["case_id"]]
            self.assertEqual(
                row, dict(**w15_pilot.public(private), case_hash=private["case_hash"])
            )
            prompt = row["prompt"]
            self.assertTrue(prompt["evidence"])
            for source in prompt["evidence"]:
                self.assertTrue(source["excerpt"] and source["pmid"].isdigit())
                if row["task"] == "support":
                    self.assertEqual(set(source), {"pmid", "excerpt"})
                    self.assertNotIn("question", prompt)
            for answer in prompt.get("answers", []):
                self.assertTrue(answer["lines"])
                for line in answer["lines"]:
                    self.assertTrue(line["citations"])
                    self.assertTrue(
                        all(0 < n <= len(prompt["evidence"]) for n in line["citations"])
                    )

    def test_partial_return_and_packet_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "fixture.jsonl"
            key = Path(d) / "key.json"
            key.write_text(json.dumps(self.key))
            row = self.cases["R23"]
            fields = {name: row[name] for name in ("task", "case_hash", "case_id")}
            record = dict(
                **fields,
                schema=self.key["schema"],
                packet_id=self.key["packet_id"],
                label="in_scope",
                reviewer_id="r1234567890abcdef",
                comment="",
                flagged=False,
            )
            path.write_text(json.dumps(record) + "\n")
            summary = w15_feedback.report(key, [path])
            comparison = summary["tasks"]["scope"]["comparators"]
            self.assertEqual(comparison["recheck_scope"]["agree"], 1)
            self.assertEqual(comparison["final_limits"]["agree"], 0)
            self.assertEqual(sum(t["pending"] for t in summary["tasks"].values()), 7)
            original = w15_pilot.build_key()
            self.assertTrue(
                set(self.cases).isdisjoint(w15_feedback.index_cases(original))
            )
            record["packet_id"] = original["packet_id"]
            path.write_text(json.dumps(record) + "\n")
            with self.assertRaisesRegex(ValueError, "Wrong review version or packet"):
                w15_feedback.report(key, [path])
