"""Exercise the complete report on synthetic traces, without corpus, model or cohort data."""
import csv
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from medharness import export
from medharness.cli import load_config
from medharness.evaluate import digest
from scripts import w10_report as report
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w9_report import templates
from scripts.w9_support import material


def synthetic_trace(g, arm):
    pool = ["1", "2", "3"] if arm == "W" else ["1", "3", "4"]
    events = [dict(stage="select", pool=["3"]), dict(stage="focus_papers", pool=list("1234"))]
    if arm == "W":
        events.append(dict(stage="primary_selection", promotions={"2": {}}))
    events.extend([dict(stage="select", pool=pool), dict(stage="writer_input", spans=["s"]),
                   dict(stage="focus_write", usage=dict(prompt=12, completion=3))])
    if arm == "D":
        events.append(dict(stage="relevance_selection", promotions={"2": {"replaces": "4"}}))
    if arm in "BD":
        papers = ["1", "2", "3"] if arm == "D" else pool
        events.extend([dict(stage="select", pool=papers), dict(stage="report_merge", papers=papers)])
    return dict(qid=g["qid"], question=g["question"], events=events,
                cost=dict(prompt_tokens=12, completion_tokens=3),
                docs={k: dict(pmid=k, title="Paper " + k, abstract="Observed result.") for k in "1234"},
                answer=[dict(text=f"Result for arm {arm}.", spans=["s"])],
                spans=dict(s=dict(key="1", text="Observed result.")))


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        kinds = ["clinical_named"] * 3 + ["clinical_open"] * 3 + ["basic_open"] * 6
        self.gold = [dict(qid=f"EXAMPLE_{i:02d}", stratum=kind, question=f"Question {i}?",
                          pmids=["1", "2"], nuggets=[dict(id=f"n{j}", text=f"Target {j}.") for j in range(1, 5)])
                     for i, kind in enumerate(kinds, 1)]
        (self.root / "locked").mkdir()
        (self.root / "locked/gold.jsonl").write_text("".join(json.dumps(g) + "\n" for g in self.gold))
        cfg = load_config("configs/judge_v2.toml")["llm"]
        inputs, reviews, votes = {}, {}, {}
        for arm in "AWBD":
            path = self.root / "run" / arm
            (path / "traces").mkdir(parents=True)
            inputs[arm], votes[arm], answers = {}, {}, []
            for i, g in enumerate(self.gold, 1):
                qid = g["qid"]
                trace = synthetic_trace(g, arm)
                (path / "traces" / f"{qid}.json").write_text(json.dumps(trace))
                answers.append(export.render(SimpleNamespace(**trace), "team", "example"))
                code = digest([cfg, SUPPORT, LABELS, material(trace, trace["answer"][0])])
                inputs[arm][qid] = [code]
                reviews[code] = dict(result=dict(support="full", overreach=False))
                credited = {"A": [1], "W": [1, 2], "B": [1, 2, 3], "D": [1, 2] if i <= 5 else [2]}[arm]
                for j in range(1, 5):
                    votes[arm][f"{i}.{j}"] = dict(first=j in credited or j == 4, second=j in credited)
            (path / "answers.jsonl").write_text("".join(json.dumps(a) + "\n" for a in reversed(answers)))
            (path / "manifest.json").write_text(json.dumps(dict(n=12, errors=[])))
        (self.root / "support.json").write_text(json.dumps(dict(inputs=inputs, reviews=reviews)))
        (self.root / "votes.json").write_text(json.dumps(votes))

    def test_dashboard_paired_statistics_and_csv(self):
        with redirect_stdout(io.StringIO()):
            report.main([str(self.root)])
        page = json.loads((self.root / "w10.json").read_text())
        metrics = json.loads((self.root / "summary.json").read_text())
        self.assertEqual((page["prompts"], page["notes"]), (templates(), []))
        self.assertEqual(len(page["questions"]), 12)
        card = page["questions"][0]
        self.assertNotIn("diagnostic", card)
        self.assertEqual(list(card["arms"]), list("AWBD"))
        self.assertEqual(card["arms"]["D"]["votes"], [2, 2, 0, 1])
        self.assertEqual(card["arms"]["D"]["refs"]["s"]["excerpt"], "Observed result.")
        self.assertEqual(metrics["pairs"]["D-A"], page["primary"])
        self.assertEqual(page["primary"], dict(net=5, gained=12, lost=7, wtl=[5, 7, 0],
                                                p=1/16, leave_one_out=[4, 5]))
        self.assertEqual({k: v["net"] for k, v in metrics["pairs"].items()},
                         {"D-A": 5, "B-A": 24, "W-A": 12, "D-W": -7, "D-B": -19})
        self.assertEqual(metrics["strata"]["open"]["n"], 9)
        self.assertEqual(metrics["strata"]["open"]["difference"]["net"], 2)
        self.assertEqual(metrics["strata"]["basic_open"]["difference"]["p"], 1)
        path = self.root / "paired.csv"
        self.assertNotIn(b"\r", path.read_bytes())
        with path.open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 48)
        self.assertEqual([r["arm"] for r in rows[:4]], list("AWBD"))
        self.assertEqual(rows[3]["credited"], "1.1 1.2")
        self.assertEqual(rows[3]["reread_ref"], "2")
        self.assertEqual(rows[0]["reread_ref"], "0")

    def test_original_and_reread_windows_are_distinct(self):
        _, metrics = report.compile_report(self.root)
        fields = ("read", "promotions", "promoted_ref", "reread", "reread_ref",
                  "relevance_promotions", "relevance_promoted_ref")
        for arm, expected in {"A": [1, 0, 0, 0, 0, 0, 0], "W": [2, 1, 1, 0, 0, 0, 0],
                              "B": [1, 0, 0, 3, 1, 0, 0], "D": [1, 0, 0, 3, 2, 1, 1]}.items():
            self.assertEqual([metrics["rows"][0][arm][k] for k in fields], expected)
            self.assertEqual([metrics["totals"][arm][k] for k in fields], [12 * v for v in expected])
            self.assertEqual(metrics["totals"][arm]["split"], 12)
            self.assertEqual(metrics["totals"][arm]["tokens"], 180)
        events = [dict(stage="select", pool=["1"]), dict(stage="relevance_selection", promotions={"3": {}})]
        self.assertEqual(report.selection_stats(events, ["1", "2"]),
                         dict(read=0, reread=0, reread_ref=0, relevance_promotions=1, relevance_promoted_ref=0))

    def test_rejects_stale_support(self):
        path = self.root / "support.json"
        support = json.loads(path.read_text())
        support["inputs"]["A"]["EXAMPLE_01"] = ["stale"]
        path.write_text(json.dumps(support))
        with self.assertRaisesRegex(ValueError, "Stale support"):
            report.compile_report(self.root)

    def test_rejects_missing_votes(self):
        path = self.root / "votes.json"
        votes = json.loads(path.read_text())
        del votes["B"]["12.4"]
        path.write_text(json.dumps(votes))
        with self.assertRaisesRegex(ValueError, "target set for B"):
            report.compile_report(self.root)

    def test_rejects_incomplete_cohort(self):
        path = self.root / "locked/gold.jsonl"
        path.write_text(json.dumps(self.gold[0]))
        with self.assertRaisesRegex(ValueError, "12 questions"):
            report.compile_report(self.root)
