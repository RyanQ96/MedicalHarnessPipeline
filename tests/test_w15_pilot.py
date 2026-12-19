"""The expert packet must be reproducible, blinded and traceable to W14."""
from collections import Counter
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import re
import tempfile
import unittest

from scripts import w15_pilot as pilot


def packet(html):
    block = re.search(r'<script id="packet" type="application/json">(.*?)</script>', html, re.S)
    return json.loads(block[1])


class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.key = pilot.build_key()
        cls.page = pilot.render(cls.key)
        cls.questions = {q["id"]: q for q in pilot.read(pilot.SOURCE / "w14.json")["questions"]}
        cls.removed = pilot.read(pilot.SOURCE / "removed.json")

    def test_minimal_public_packet_and_hashes(self):
        data = packet(self.page)
        self.assertEqual(data["packet_id"], pilot.digest(dict(schema=pilot.SCHEMA, cases=self.key["cases"])))
        self.assertEqual(data["packet_id"], self.key["packet_id"])
        self.assertEqual(Counter(c["task"] for c in data["cases"]),
                         dict(support=3, scope=3, coverage=2, conflict=3, preference=1))
        for i, (case, visible) in enumerate(zip(self.key["cases"], data["cases"], strict=True), 1):
            self.assertEqual(visible, dict(**pilot.public(case), case_hash=pilot.digest(pilot.public(case))))
            self.assertEqual(visible["case_id"], f"R{i:02d}")
            self.assertEqual(visible["choices"][-2:], ["unsure", "skip"])
            self.assertLessEqual(set(case["comparators"].values()), set(case["choices"][:-2]))
            self.assertEqual("question" not in visible["prompt"], i <= 3)
        self.assertIn("both_poor", data["cases"][-1]["choices"])
        self.assertIn("tie", data["cases"][-1]["choices"])
        self.assertNotRegex(self.page, r"W14_EXT|\b[B-E][12]\b|scope_filter|sentence_screen|reader_[12]|comparators")
        self.assertNotRegex(self.page, r"https?://|fetch\(|XMLHttpRequest|localStorage|sessionStorage|innerHTML")
        self.assertIn("default-src 'none'", self.page)

    def test_excerpts_and_coverage(self):
        for case in self.key["cases"]:
            p, src, task = case["prompt"], case["source"], case["task"]
            q = self.questions[src["question_id"]]
            with self.subTest(case=case["case_id"]):
                if task != "support":
                    self.assertEqual(p["question"], q["question"])
                for row in p["evidence"]:
                    self.assertTrue(row["pmid"].isdigit())
                    if task == "support":
                        self.assertEqual(set(row), {"pmid", "excerpt"})
                    else:
                        self.assertIn(row["year"], range(1990, 2027))

                def check(items, original):
                    self.assertEqual([(e["pmid"], e["excerpt"]) for e in items],
                                     [(r["url"].split("/")[-2], r["excerpt"]) for r in original])

                if task == "scope":
                    rows = self.removed[q["id"]][src["arm"]]
                    candidate, = [r for r in rows if r["code"] == src["candidate"]]
                    self.assertEqual(p["claim"], candidate["text"])
                    check(p["evidence"], candidate["sources"])
                elif task in ("support", "conflict"):
                    arm = q["arms"][src["arm"]]
                    if task == "support":
                        line = arm["answer"][src["sentence"] - 1]
                        self.assertEqual(line["text"], p["claim"])
                        self.assertEqual(line["refs"], src["refs"])
                        self.assertEqual(line["support"], case["comparators"]["sentence_screen"])
                    check(p["evidence"], [arm["refs"][k] for k in src["refs"]])
                else:
                    if task == "coverage":
                        self.assertEqual(p["target"], q["targets"][src["target"] - 1])
                    for group in p["answers"]:
                        name = src["arms"][group["side"]] if task == "preference" else src["arm"]
                        arm = q["arms"][name]
                        for line, original in zip(group["lines"], arm["answer"], strict=True):
                            self.assertEqual(line["text"], original["text"])
                            check([p["evidence"][i - 1] for i in line["citations"]],
                                  [arm["refs"][k] for k in original["refs"]])

    def test_support_balance_and_original_screen(self):
        screen = pilot.read(pilot.SOURCE / "support.json")
        support = [c for c in self.key["cases"] if c["task"] == "support"]
        self.assertEqual([c["comparators"]["sentence_screen"] for c in support], ["full", "partial", "none"])
        self.assertEqual([len({e["pmid"] for e in c["prompt"]["evidence"]}) for c in support], [1, 2, 2])
        for case in support:
            src = case["source"]
            review_id = screen["inputs"][src["arm"]][src["question_id"]][src["sentence"] - 1]
            self.assertEqual(case["comparators"]["sentence_screen"], screen["reviews"][review_id]["result"]["support"])

    def test_scope_cases(self):
        cases = [c for c in self.key["cases"] if c["task"] == "scope"]
        clear = [c for c in cases if c["source"]["question_id"] == "W14_EXT_06"]
        self.assertEqual({c["source"]["candidate"] for c in clear}, {"C12", "C13"})
        for case in clear:
            self.assertEqual(case["source"]["arm"], "C1")
            self.assertEqual({(e["pmid"], e["year"]) for e in case["prompt"]["evidence"]},
                             {("39555823", 2025)})
        self.assertTrue(any("overall survival" in c["prompt"]["claim"] for c in cases))
        truncated, = [c for c in cases if c["source"]["candidate"] == "C10"]
        self.assertNotIn("linked", truncated["comparators"])
        self.assertEqual({c["comparators"]["confirmation"] for c in clear}, {"in_scope", "out_of_scope"})

    def test_quoted_text_cannot_break_script(self):
        key = pilot.build_key()
        marker = '</script><script>alert("wrong")</script>'
        key["cases"][0]["prompt"]["claim"] = marker
        page = pilot.render(key)
        self.assertNotIn(marker, page)
        self.assertEqual(packet(page)["cases"][0]["prompt"]["claim"], marker)

    def test_generate_and_check(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            args = ["--out", tmp]
            pilot.main(args)
            pilot.main(args + ["--check"])
            self.assertEqual(pilot.read(Path(tmp) / "review-key.json"), self.key)
            path = Path(tmp) / "review.html"
            self.assertEqual(path.read_text(), self.page)
            path.write_text("stale")
            with self.assertRaisesRegex(SystemExit, "stale"):
                pilot.main(args + ["--check"])
