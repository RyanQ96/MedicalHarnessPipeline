import json
import tempfile
import unittest
from pathlib import Path

from medharness import evaluate
from scripts.oracle_metrics import ARMS, GOLD, PROBES, markdown, summarize


class OracleMetricsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.runs = {arm: self.root / arm for arm in ARMS}
        self.gold = evaluate.read_jsonl(GOLD)
        for arm, run in self.runs.items():
            (run / "judge_v2").mkdir(parents=True)
            with (run / "answers.jsonl").open("w") as f:
                for g in self.gold:
                    row = dict(metadata=dict(info_need_id=g["qid"], info_need=g["question"]),
                               sentences=[{"sentence1": {"text": arm}}])
                    print(json.dumps(row), file=f)
                    # Two supported claims target the same fact. A third is an unsupported match.
                    target = "n1" if arm == "A" else "n2"
                    hits = [target, target] if g["qid"] == "PMT2_1" else [None, None]
                    claims = []
                    for i, hit in enumerate([*hits, "n3"]):
                        claims.append(dict(sentence=1, text=f"Claim {i}", supported=i < 2,
                                           support_refs=["1"] if i < 2 else [], nuggets=[hit] if hit else [],
                                           missing={n["id"]: [] if hit == n["id"] else ["e1"]
                                                    for n in g["nuggets"]}))
                    matched = sum(bool(hit) for hit in hits)
                    counts = dict(output=3, reference=len(g["nuggets"]), matched=matched,
                                  covered=int(bool(matched)), tp=0, fp=0, fn=0)
                    j = dict(claims=claims, counts=counts, answer_hash=evaluate.digest(row),
                             gold_hash=evaluate.digest(g), judge="model", protocol="v2",
                             key=evaluate.digest([row, g, "model", "v2"]))
                    (run / "judge_v2" / (g["qid"] + ".json")).write_text(json.dumps(j))

    def test_paired_coverage_uses_supported_unique_ids_and_macro_f1(self):
        report = summarize(self.runs)
        a = report["arms"]["A"]
        self.assertEqual((a["covered"], a["direct"], a["other"]), (1, 1, 0))
        self.assertEqual((a["matched"], a["supported"], a["output"]), (2, 12, 18))
        self.assertEqual(a["questions"]["PMT2_1"]["stages"]["PMT2_1/n3"], "unsupported")
        self.assertAlmostEqual(a["macro_gnf1"], (2 * (2 / 3) * (1 / 6) / (2 / 3 + 1 / 6)) / 6)
        self.assertEqual(report["contrasts"]["A:B"], dict(
            gained=["PMT2_1/n2"], lost=["PMT2_1/n1"], delta_direct=-1, delta_other=1, delta_gnf1=0))
        self.assertEqual(report["contrasts"]["C:E"]["gained"], [])
        self.assertIn("A → B | Q1/n2 | Q1/n1", markdown(report))

    def test_rejects_incomplete_or_duplicate_answers(self):
        path = self.runs["E"] / "answers.jsonl"
        rows = path.read_text().splitlines()
        for changed in [rows[:-1], rows + rows[:1]]:
            path.write_text("\n".join(changed))
            with self.assertRaisesRegex(ValueError, "Missing or duplicate"):
                summarize(self.runs)

    def test_rejects_mixed_protocol_stale_hash_incomplete_matches_or_bad_counts(self):
        path = self.runs["B"] / "judge_v2/PMT2_1.json"
        original = path.read_text()
        for field, value, error in [("protocol", "other", "protocol"), ("gold_hash", "bad", "Stale"),
                                    ("answer_hash", "bad", "Stale"), ("key", "bad", "Stale"),
                                    ("claims", [], "Incomplete"), ("counts", {"output": 42}, "Inconsistent")]:
            with self.subTest(field=field):
                path.write_text(json.dumps(dict(json.loads(original), **{field: value})))
                with self.assertRaisesRegex(ValueError, error):
                    summarize(self.runs)

    def test_rejects_different_decisions_for_identical_inputs(self):
        self.runs["C"] = self.runs["B"]
        self.assertEqual(summarize(self.runs)["contrasts"]["B:C"]["lost"], [])
        path = self.runs["D"] / "answers.jsonl"
        path.write_text((self.runs["B"] / "answers.jsonl").read_text())
        path = self.runs["D"] / "judge_v2/PMT2_1.json"
        j = json.loads((self.runs["B"] / "judge_v2/PMT2_1.json").read_text())
        j["claims"][0]["text"] = "Different split"
        path.write_text(json.dumps(j))
        with self.assertRaisesRegex(ValueError, "identical input"):
            summarize(self.runs)

    def test_rejects_duplicate_probe_even_if_total_counts_agree(self):
        path = self.root / "probes.csv"
        lines = PROBES.read_text().splitlines()
        lines[3] = lines[1]
        path.write_text("\n".join(lines))
        with self.assertRaisesRegex(ValueError, "one scope per Demo fact"):
            summarize(self.runs, probes=path)
