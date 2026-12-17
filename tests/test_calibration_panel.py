"""No real answers, reviewers or services required."""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts import calibration_panel as panel


def demo():
    qs = sorted({q for q, _, _ in panel.DEMO})
    answers, gold = [], []
    for q in qs:
        qid = f"PMT2_{q}"
        md = dict(info_need_id=qid, info_need=qid)
        sentences = [{f"sentence{i}": dict(text=f"Sentence {q}.{i}", supported_citations=[str(i)])}
                     for i in range(1, 6)]
        refs = [dict(reference_id=str(i), ref_excerpt=f"Source {q}.{i}") for i in range(1, 6)]
        answers.append(dict(metadata=md, sentences=sentences, references=refs))
        nuggets = [dict(id=f"n{n}", text=f"Fact {q}.{n}") for n in range(1, 9)]
        gold.append(dict(qid=qid, question=qid, nuggets=nuggets))
    return list(panel.demo(answers, gold))


def history():
    rows, votes = [], {k: {} for k in panel.ARMS}
    for i in range(30):
        uid = f"{i:020x}"
        task = ["match", "support"][i % 2]
        rows.append(dict(id=uid, task=task, question=f"Question {i}", claim=f"Claim {i}",
                         nugget="Old fact", excerpts=["Paper"], reason="secret", v2=True))
        for arm in votes:
            votes[arm][uid] = i < 15 and arm == "q3-off"
    return rows, votes


class PanelTests(unittest.TestCase):
    def test_linked_pairs(self):
        rows = demo()
        self.assertEqual(len(rows), 12)
        self.assertEqual(rows[0][0]["claim"], "Sentence 2.2\nSentence 2.4")
        self.assertEqual(rows[1][0]["excerpts"], ["Source 2.2"])
        self.assertEqual(rows[3][0]["excerpts"], ["Source 2.4"])
        self.assertNotIn("question", rows[1][0])
        self.assertEqual(rows[4][1]["sentences"], [5])

    def test_deterministic_selection_and_blinding(self):
        rows, votes = history()
        data, mapping = panel.select(demo(), rows, votes)
        self.assertEqual((data, mapping), panel.select(demo(), list(reversed(rows)), votes))
        self.assertEqual(len(mapping), 30)
        for task in ("match", "support"):
            counts = Counter(v["group"] for v in mapping.values() if v["task"] == task)
            self.assertEqual(counts, dict(demo=6, agree=3, disagree=6))
        self.assertFalse(set(mapping).intersection(votes["q3-off"]))
        self.assertNotIn("secret", json.dumps(data))
        self.assertNotIn("predictions", json.dumps(data))
        votes["q4-high"].pop(rows[0]["id"])
        with self.assertRaisesRegex(ValueError, "Mismatched"):
            panel.select(demo(), rows, votes)

    def test_backfill_with_controls(self):
        rows, votes = history()
        votes["q3-off"] = votes["q4-off"]
        data, mapping = panel.select(demo(), rows, votes)
        self.assertEqual(Counter(r["group"] for r in mapping.values()), dict(agree=18, demo=12))
        self.assertEqual(len(data["items"]), 30)

    def test_accuracy_denominators(self):
        rows = [dict(id=str(n), reviewed=n != 5, decision=decision)
                for n, decision in enumerate([True, True, False, False, None, None, False])]
        votes = {str(n): n % 2 == 0 for n in range(6)}
        self.assertEqual(panel.metrics(rows, votes),
                         dict(tp=1, tn=1, fp=1, fn=1, pending=1, unsure=1, unavailable=1, n=4, accuracy=.5))
        self.assertIsNone(panel.metrics(rows[4:], votes)["accuracy"])

    def test_manifest_validation_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            data, keys = panel.select(demo(), *history())
            rows, sha = data["items"], data["batch_sha256"]
            (folder / "private.json").write_text(json.dumps(dict(private=keys, settings={}, batch_sha256=sha)))
            (folder / "blind.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            answers = [dict(id=r["id"], task=r["task"], batch_sha256=sha, reviewed=True,
                            decision=False, reason="") for r in rows]
            export = folder / "export.jsonl"
            export.write_text("".join(json.dumps(r) + "\n" for r in answers))
            report = panel.report(folder, [export], [])
            self.assertEqual(report["reviews"][0]["scores"]["q3-off"]["support"]["all"]["n"], 9)
            path = folder / "replay.jsonl"
            predictions = [dict(id=r["id"], decision=False, usage={"finish": "stop"}, rubric=panel.RUBRIC)
                           for r in reversed(rows)]
            path.write_text("".join(json.dumps(r) + "\n" for r in predictions))
            header = dict(inputs=panel.digest(panel.index(rows)), items=30, protocol=panel.RUBRIC, settings={})
            manifest = path.with_suffix(".manifest.json")
            manifest.write_text(json.dumps(header))
            report = panel.report(folder, [export, export], [f"judge={path}"])
            self.assertEqual(len(report["reviews"]), 2)
            with self.assertRaisesRegex(ValueError, "Wrong model"):
                panel.report(folder, [export], [f"q4-high={path}"])
            self.assertEqual(report["reviews"][0]["scores"]["judge"]["support"]["all"]["tn"], 15)
            manifest.write_text(json.dumps(dict(header, inputs="stale")))
            with self.assertRaisesRegex(ValueError, "Invalid predictions"):
                panel.report(folder, [export], [f"judge={path}"])
            manifest.write_text(json.dumps(header))
            path.write_text(json.dumps(predictions[0]))
            with self.assertRaisesRegex(ValueError, "Invalid predictions"):
                panel.report(folder, [export], [f"judge={path}"])
            (folder / "private.json").write_text(json.dumps(dict(private=keys, settings={}, batch_sha256="stale")))
            with self.assertRaisesRegex(ValueError, "Private key"):
                panel.report(folder, [export], [])
