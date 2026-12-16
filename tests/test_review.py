import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from medharness.evaluate import PROMPTS, digest
from medharness.review import build_queue


def claim(text, sentence=1, match=False, supported=True):
    return dict(text=text, sentence=sentence, nuggets=["n1"] if match else [], supported=supported)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.gold = self.root / "gold.jsonl"
        self.gold.write_text("".join(json.dumps(dict(qid=f"q{i}", question=f"Question {i}",
                                                     nuggets=[dict(id="n1", text="Fact", importance="vital")])) + "\n"
                                     for i in range(6)))

    def run_dir(self, v2, v1=None, name="run", questions=1):
        run = self.root / name
        (run / "judge_v2").mkdir(parents=True)
        (run / "judge").mkdir()
        with (run / "answers.jsonl").open("w") as f:
            for i in range(questions):
                qid = f"q{i}"
                row = dict(metadata=dict(info_need_id=qid, team_id="secret"),
                           sentences=[{"sentence1": dict(supported_citations=[2, "1"])},
                                      {"sentence2": dict(supported_citations=[])}],
                           references=[dict(reference_id="1", ref_excerpt="one"),
                                       dict(reference_id=2, ref_excerpt="two"),
                                       dict(reference_id=3, ref_excerpt="secret")])
                f.write(json.dumps(row) + "\n")
                for folder, claims in [("judge", v1), ("judge_v2", v2)]:
                    if claims is not None:
                        (run / folder / f"{qid}.json").write_text(json.dumps(dict(claims=claims, judge="secret")))
        return run

    def test_blind_alignment_and_citation_scope(self):
        run = self.run_dir([claim("Alpha beta"), claim("Gamma", supported=False)],
                           [claim("Gamma"), claim("Alpha   beta", match=True)])
        rows, keys = build_queue([run], self.gold)
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["task"] for r in rows}, {"match", "support"})
        self.assertNotIn("secret", json.dumps(rows))
        for row, key in zip(rows, keys):
            self.assertEqual(row["id"], key["id"])
            self.assertIsNone(row["decision"])
            self.assertEqual(key["reason"], "disagreement")
            self.assertEqual((key["v1"], key["v2"]), (True, False))
            field = "nugget" if row["task"] == "match" else "excerpts"
            self.assertEqual(set(row), {"id", "task", "question", "claim", "decision", field})
            if field == "nugget":
                self.assertEqual((row["claim"], row[field], key["nugget_id"]), ("Alpha beta", "Fact", "n1"))
            else:
                self.assertEqual((row["claim"], row[field], key["claim_index"]), ("Gamma", ["two", "one"], 2))

    def test_no_alignment_by_position_or_between_sentences(self):
        run = self.run_dir([claim("A", sentence=2), claim("B"), claim("C")],
                           [claim("A", match=True), claim("B", match=True), claim("B"), claim("C+")])
        rows, keys = build_queue([run], self.gold)
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(k["v1"] is None and k["reason"] == "v2_only" for k in keys))
        self.assertEqual(next(r for r in rows if r["claim"] == "A")["task"], "match")

    def test_v2_hashes_match_current_inputs(self):
        run = self.run_dir([claim("A")])
        path = run / "judge_v2/q0.json"
        cached = json.loads(path.read_text())
        cached["answer_hash"] = digest(json.loads((run / "answers.jsonl").read_text()))
        cached["gold_hash"] = digest(json.loads(self.gold.read_text().splitlines()[0]))
        path.write_text(json.dumps(cached))
        self.assertEqual(len(build_queue([run], self.gold)[0]), 1)
        for field in ("answer_hash", "gold_hash"):
            path.write_text(json.dumps({**cached, field: "stale"}))
            with self.assertRaisesRegex(ValueError, field):
                build_queue([run], self.gold)

    def test_legacy_key_reconstruction_and_stale_fallback(self):
        run = self.run_dir([claim("A")], [claim("A", match=True)])
        path = run / "judge/q0.json"
        cached = json.loads(path.read_text())
        answer = json.loads((run / "answers.jsonl").read_text())
        gold = json.loads(self.gold.read_text().splitlines()[0])
        cached["key"] = digest([answer, gold, cached["judge"], PROMPTS])
        path.write_text(json.dumps(cached))
        gold.update(gold_status="provisional", out_of_corpus_pmids=["1"])
        gold["nuggets"][0]["key_elements"] = ["Fact"]
        self.gold.write_text(json.dumps(gold))
        self.assertEqual(build_queue([run], self.gold)[1][0]["reason"], "disagreement")
        gold["nuggets"][0]["text"] = "Changed"
        self.gold.write_text(json.dumps(gold))
        key = build_queue([run], self.gold)[1][0]
        self.assertEqual(key["reason"], "v2_only")
        self.assertIsNone(key["v1"])

    def test_positive_match_and_recheck_each_get_a_slot(self):
        flagged = dict(claim("Borderline"), missing={"n1": ["recheck: missing population"]})
        others = [claim(f"Other {i}", match=True) for i in range(10)]
        run = self.run_dir([claim("Accepted", match=True), flagged, *[claim(c["text"]) for c in others]],
                           [claim("Accepted", match=True), claim("Borderline", match=True), *others])
        rows, keys = build_queue([run], self.gold, limit=2)
        self.assertEqual({r["claim"] for r in rows}, {"Accepted", "Borderline"})
        self.assertTrue(all(k["task"] == "match" for k in keys))
        self.assertTrue(any(k["recheck"] and k["reason"] == "disagreement" for k in keys))
        self.assertNotIn("recheck", json.dumps(rows))

    def test_no_v1_and_duplicates(self):
        one = self.run_dir([claim("Same claim")])
        two = self.run_dir([claim("Same  claim")], name="second")
        rows, keys = build_queue([one, two], self.gold)
        self.assertEqual(len(rows), 1)
        self.assertIsNone(keys[0]["v1"])
        self.assertEqual(build_queue([one], self.gold, limit=0), ([], []))
        with self.assertRaises(ValueError):
            build_queue([one], self.gold, limit=-1)

    def test_reproducible_balanced_batch(self):
        v2 = [claim("Match"), claim("Support"), claim("Audit positive", match=True),
              claim("Audit negative", supported=False)]
        run = self.run_dir(v2, [claim("Match", match=True), claim("Support", supported=False), *v2[2:]], questions=6)
        rows, keys = build_queue([run], self.gold, seed=1)
        self.assertEqual((rows, keys), build_queue([run], self.gold, seed=1))
        self.assertEqual(len(set(r["id"] for r in rows)), 12)
        self.assertEqual(set(Counter(k["qid"] for k in keys).values()), {2})
        audits = [k for k in keys if k["reason"] == "agreement"]
        self.assertEqual(Counter(k["v2"] for k in audits), {True: 2, False: 2})
        self.assertEqual({k["task"] for k in keys if k["reason"] == "disagreement"}, {"match", "support"})

    def test_paired_review_only_replays_text_and_sentence(self):
        from unittest.mock import Mock
        run = self.run_dir([claim("A", match=True)], [claim("Z")])
        j = Mock(model="test")
        j.assess_v1.return_value = ([claim("A", match=False)], [])
        rows, keys = build_queue([run], self.gold, paired_judge=j)
        self.assertEqual(j.assess_v1.call_args.args[0], [dict(text="A", sentence=1)])
        self.assertEqual(keys[0]["reason"], "disagreement")
        self.assertEqual(keys[0]["comparison"], "v1_on_v2_split")
        self.assertNotIn("comparison", rows[0])
