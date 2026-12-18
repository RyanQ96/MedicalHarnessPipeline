"""Audit released measurements without running a model or unsealing future cohorts."""
from hashlib import sha256
import json
import random
from pathlib import Path
import unittest

from medharness.evaluate import read_jsonl
from scripts.w7_blind import packet, read_votes
from scripts.w8_blind import score
from scripts.w9_report import compare, sign_test
from scripts.w9_run import ARMS
from scripts.w9_seal import identities
from scripts.w10_run import ARMS as NEW_ARMS
from scripts.w11_run import ARMS as STUDY_ARMS


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "docs/results/w9"


class PublishedStudy(unittest.TestCase):
    def test_signs(self):
        self.assertEqual(sign_test(0, 0), 1)
        self.assertEqual(sign_test(5, 0), 1/16)
        self.assertEqual(sign_test(0, 5), 1/16)
        self.assertEqual(sign_test(3, 3), 1)

    def test_paired(self):
        rows = [{"x": dict(hits=1, credited=["a"]), "y": dict(hits=1, credited=["b"])},
                {"x": dict(hits=2, credited=["c", "d"]), "y": dict(hits=0, credited=[])}]
        self.assertEqual(compare(rows, "x", "y"), dict(net=-2, gained=1, lost=3, wtl=[0, 1, 1],
                                                        p=1.0, leave_one_out=[-2, 0]))

    def test_cohort(self):
        for cohort in ["w9", "w10", "w11"]:
            with self.subTest(cohort=cohort):
                self.check_cohort(cohort)

    def check_cohort(self, cohort):
        files = json.loads((RESULTS.parent / cohort / "cohort.json").read_text())["sha256"]
        for name, expected in files.items():
            path = ROOT / "eval" / (cohort + "_extension_" + name)
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), expected)
        current = ROOT / f"eval/{cohort}_extension_gold.jsonl"
        seen = {item for p in (ROOT / "eval").glob("*gold*.jsonl") if p != current
                for g in read_jsonl(p) for item in identities(g)}
        for g in read_jsonl(current):
            keys = set(identities(g))
            self.assertFalse(keys & seen)
            seen.update(keys)

    def test_blind_reproduction(self):
        """Rebuild randomized packets from the actual final answer texts and citations."""
        source = ROOT / "docs/dashboard/src"
        new = RESULTS.parent / "w10"
        self.check_votes("w9", RESULTS, source / "w9.json", ARMS)
        self.check_votes("w10", new, source / "w10.json", NEW_ARMS)
        self.check_votes("w11", RESULTS.parent / "w11", source / "w11.json", STUDY_ARMS)
        self.check_votes("w9", new / "replay", new / "replay/dashboard.json", NEW_ARMS)

    def check_votes(self, cohort, results, snapshot, arms):
        gold = read_jsonl(ROOT / f"eval/{cohort}_extension_gold.jsonl")
        page = json.loads(snapshot.read_text())
        summary = json.loads((results / "summary.json").read_text())
        rng = random.Random(781342)
        packets = {}
        for i, (g, card) in enumerate(zip(gold, page["questions"], strict=True), 1):
            self.assertEqual((card["question"], card["targets"]), (g["question"], [n["text"] for n in g["nuggets"]]))
            traces = {}
            for k in arms:
                arm = card["arms"][k]
                traces[k] = dict(qid=card["id"], question=card["question"],
                                 answer=[dict(text=r["text"], spans=r["refs"]) for r in arm["answer"]],
                                 spans={key: dict(text=v["excerpt"]) for key, v in arm["refs"].items()})
            packets[str(i)] = packet(g, traces, rng)

        def votes(key):
            return read_votes([results / f"{key}{batch}.json" for batch in range(1, 1 + len(gold) // 6)])

        result = score(gold, packets, votes("a"), votes("b"))
        for i, (card, row) in enumerate(zip(page["questions"], summary["rows"], strict=True), 1):
            for k in arms:
                scores = [result[k][f"{i}.{j}"] for j in range(1, 5)]
                self.assertEqual(card["arms"][k]["votes"], [v["first"] + v["second"] for v in scores])
                self.assertEqual(row[k]["hits"], sum(v["both"] for v in scores))
                self.assertEqual(row[k]["credited"], [f"{i}.{j}" for j, v in enumerate(scores, 1) if v["both"]])
        self.assertEqual(page["primary"], compare(summary["rows"], "A", "D"))
