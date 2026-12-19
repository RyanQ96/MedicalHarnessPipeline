"""Synthetic W16 traces, no model calls, corpus or sealed questions."""
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest

from medharness.cli import load_config
from medharness.evaluate import digest
from scripts import w16_measure as measure
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w9_support import material


class MeasureTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "locked").mkdir()
        gold = [dict(qid=f"W16_EXT_{i:02d}", question=f"Question {i}?",
                     nuggets=[dict(id=f"n{j}", text=f"Claim {j}.") for j in range(1, 5)])
                for i in range(1, 13)]
        (self.root / "locked/gold.jsonl").write_text("".join(json.dumps(g) + "\n" for g in gold))
        cfg = load_config("configs/judge_v2.toml")["llm"]
        votes, inputs, reviews = {}, {}, {}
        for arm in "ARBCD":
            path = self.root / "run" / arm / "traces"
            path.mkdir(parents=True)
            votes[arm], inputs[arm] = {}, {}
            for i, g in enumerate(gold, 1):
                qid = g["qid"]
                edit = arm == "D" and i <= 8
                hits = {1}
                if edit:
                    hits = {1, 2} if i <= 6 else {2} if i == 7 else set()
                for j in range(1, 5):
                    votes[arm][f"{i}.{j}"] = dict(first=j in hits or j == 4, second=j in hits, both=j in hits)
                tokens = 10 if arm == "A" else 15
                trace = dict(qid=qid, question=g["question"],
                             docs={k: dict(pmid=k, title="Study", abstract="Shared excerpt.") for k in "12"},
                             spans=dict(a=dict(key="1", text="Shared excerpt."), b=dict(key="1", text="Study"),
                                        c=dict(key="2", text="Shared excerpt.")),
                             answer=[dict(text=f"{'Edited' if edit else 'Result'} {i}.",
                                          spans=["a", "b"] if arm == "R" else ["a"]),
                                     dict(text="Two studies.", spans=["a", "c"])],
                             events=[dict(usage=dict(prompt=tokens - 2, completion=2))],
                             cost=dict(llm_calls=1, prompt_tokens=tokens - 2, completion_tokens=2))
                if i == 1:
                    trace["answer"].append(dict(text="Edited again." if edit else "More findings.", spans=["c"]))
                (path / f"{qid}.json").write_text(json.dumps(trace))
                codes = inputs[arm][qid] = []
                for s in trace["answer"]:
                    code = digest([cfg, SUPPORT, LABELS, material(trace, s)])
                    codes.append(code)
                    partial = s["text"] == "Edited 7."
                    reviews[code] = dict(result=dict(support="partial" if partial else "full", overreach=partial))
        (self.root / "votes.json").write_text(json.dumps(votes))
        (self.root / "support.json").write_text(json.dumps(dict(model=cfg["model"], inputs=inputs, reviews=reviews)))

    def test_end_to_end(self):
        with redirect_stdout(io.StringIO()) as output:
            measure.main([str(self.root)])
        report = json.loads((self.root / "summary.json").read_text())
        self.assertEqual(json.loads(output.getvalue()), dict(totals=report["totals"], pairs=report["pairs"]))
        self.assertEqual(set(report["pairs"]), {"R-A", "B-A", "C-A", "D-A", "B-R", "C-B", "D-C"})
        d = report["totals"]["D"]
        self.assertEqual((d["facts"], d["first"], d["second"], d["both"], d["split"]), (48, 29, 17, 17, 12))
        self.assertEqual((d["supported"], d["sentences"], d["multi_supported"], d["multi_sentences"]),
                         (24, 25, 12, 12))
        self.assertEqual((d["calls"], d["tokens"], d["overreach"]), (12, 180, 1))
        self.assertEqual((d["edits"], d["changed_questions"], d["edited_supported"]), (9, 8, 8))
        self.assertEqual(report["totals"]["R"]["edits"], 0)
        self.assertEqual(report["pairs"]["R-A"]["sign_p"], 1.0)
        self.assertEqual(report["pairs"]["D-A"], dict(
            wins=6, ties=5, losses=1, sign_p=1/8, gains=7, lost=2, delta=5, leave_one_out=[4, 6], cost_ratio=1.5))
        with (self.root / "paired.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 84)
        swap = next(r for r in rows if r["pair"] == "D-C" and r["qid"] == "W16_EXT_07")
        self.assertEqual((swap["delta"], swap["gained_ids"], swap["lost_ids"]), ("0", "7.2", "7.1"))

    def test_reject_mismatches(self):
        trace = "run/D/traces/W16_EXT_01.json"
        for name, change, error in [
            ("votes.json", lambda v: v["A"].pop("1.1"), "target set"),
            ("votes.json", lambda v: v["A"]["1.1"].update(both=False), "blind vote"),
            ("votes.json", lambda v: v["B"]["1.4"].update(first=False), "identical"),
            ("support.json", lambda s: s["inputs"]["A"].pop("W16_EXT_01"), "question set"),
            ("support.json", lambda s: s["inputs"]["A"]["W16_EXT_01"].reverse(), "Stale support"),
            ("support.json", lambda s: s["reviews"].popitem(), "support reviews"),
            (trace, lambda t: t.update(qid="W16_EXT_02"), "Question"),
            (trace, lambda t: t["events"][0]["usage"].update(prompt=123), "token counts"),
            (trace, lambda t: t["cost"].update(llm_calls=2), "call count"),
            (trace, lambda t: t["answer"].pop(), "sentence count"),
            (trace, lambda t: t["answer"][0].update(spans=["c"]), "article attribution"),
            (trace, lambda t: t["answer"][0].update(spans=["unknown"]), "Invalid article"),
            (trace, lambda t: t["docs"]["1"].update(pmid="2"), "Invalid article"),
            (trace, lambda t: t["spans"]["a"].update(text="Other"), "source span"),
            (trace, lambda t: t["answer"][1].update(text="New."), "multi-paper"),
            (trace, lambda t: t["answer"][1].update(spans=["c", "a"]), "multi-paper"),
        ]:
            with self.subTest(name=name, error=error):
                path = self.root / name
                old = path.read_text()
                obj = json.loads(old)
                change(obj)
                path.write_text(json.dumps(obj))
                try:
                    with self.assertRaisesRegex(ValueError, error):
                        measure.main([str(self.root)])
                    self.assertFalse((self.root / "summary.json").exists())
                finally:
                    path.write_text(old)

    def test_reject_duplicate_question(self):
        path = self.root / "locked/gold.jsonl"
        path.write_text(path.read_text().replace("W16_EXT_12", "W16_EXT_01"))
        with self.assertRaisesRegex(ValueError, "distinct W16"):
            measure.compile_report(self.root)
