"""Exercise W11 reporting with synthetic traces, exports and votes only."""
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from medharness import export
from medharness.cli import load_config
from medharness.evaluate import digest
from scripts import w11_report as report
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w9_support import material


def synthetic_trace(g, arm):
    events = [dict(stage="focus_papers", pool=list("12345")), dict(stage="select", pool=["1", "4"]),
              dict(stage="writer_input", spans=["s"]), dict(stage="focus_write", usage=dict(prompt=12, completion=3)),
              dict(stage="select", pool=["2", "4"]), dict(stage="report_merge", papers=["2", "4"])]
    if arm in "BGD":
        events.append(dict(stage="study_expand", added=["1", "5"]))
    if arm in "GD":
        events.extend(dict(stage="study_map", key=k) for k in "2415")
        events.extend(dict(stage="study_check", accepted=v, repair=False) for v in (True, False))
    if arm == "D":
        events.append(dict(stage="study_check", accepted=True, repair=True))
    return dict(qid=g["qid"], question=g["question"], events=events,
                cost=dict(prompt_tokens=12, completion_tokens=3),
                docs={k: dict(pmid=k, title="Paper " + k, abstract="Observed result.") for k in "12345"},
                answer=[dict(text=f"Result for {arm}.", spans=["s"])],
                spans=dict(s=dict(key="1", text="Observed result.")))


def json_lines(items):
    return "".join(json.dumps(item) + "\n" for item in items)


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        kinds = ["clinical_named"] * 8 + ["clinical_open"] * 8 + ["basic_open"] * 8
        self.gold = [dict(qid=f"EXAMPLE_{i:02d}", stratum=kind, question=f"Question {i}?",
                          pmids=list("123" if i % 8 in (7, 0) else "12"),
                          nuggets=[dict(id=f"n{j}", text=f"Target {j}.") for j in range(1, 5)])
                     for i, kind in enumerate(kinds, 1)]
        (self.root / "locked").mkdir()
        self.gold_path = self.root / "locked/gold.jsonl"
        self.gold_path.write_text(json_lines(self.gold))
        cfg = load_config("configs/judge_v2.toml")["llm"]
        inputs, reviews, votes = {}, {}, {}
        for arm in "ABGD":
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
                # D gains one target on six, loses one on one, and trades targets on seventeen.
                d = [1, 2] if i <= 6 else [] if i == 7 else [2]
                credited = {"A": [1], "B": [1, 2], "G": [1, 2, 3], "D": d}[arm]
                for j in range(1, 5):
                    hit = j in credited
                    votes[arm][f"{i}.{j}"] = dict(first=hit or j == 4, second=hit, both=hit)
            (path / "answers.jsonl").write_text(json_lines(reversed(answers)))
            (path / "manifest.json").write_text(json.dumps(dict(n=24, errors=[])))
        (self.root / "support.json").write_text(json.dumps(dict(inputs=inputs, reviews=reviews)))
        (self.root / "votes.json").write_text(json.dumps(votes))

    def test_cli_dashboard_pairs_strata_and_csv(self):
        out = io.StringIO()
        with redirect_stdout(out):
            report.main([str(self.root)])
        page = json.loads((self.root / "w11.json").read_text())
        metrics = json.loads((self.root / "summary.json").read_text())
        self.assertEqual(json.loads(out.getvalue()), {k: v for k, v in metrics.items() if k != "rows"})
        self.assertEqual([q["papers"] for q in page["questions"]], ([2] * 6 + [3] * 2) * 3)
        card = page["questions"][0]
        self.assertEqual(list(card["arms"]), list("ABGD"))
        self.assertEqual(card["arms"]["D"]["votes"], [2, 2, 0, 1])
        self.assertEqual(card["arms"]["D"]["refs"]["s"]["excerpt"], "Observed result.")
        self.assertEqual(page["primary"], metrics["pairs"]["D-A"])
        self.assertEqual(page["primary"], dict(net=5, gained=23, lost=18, wtl=[6, 17, 1],
                                               p=1/8, leave_one_out=[4, 6]))
        self.assertEqual({k: v["net"] for k, v in metrics["pairs"].items()},
                         {"D-A": 5, "B-A": 24, "G-B": 24, "D-G": -43, "D-B": -19})
        strata = metrics["strata"]
        self.assertEqual({k: s["n"] for k, s in strata.items()},
                         dict(clinical_named=8, clinical_open=8, basic_open=8, open=16, two_papers=18, three_papers=6))
        self.assertEqual(strata["open"]["difference"]["p"], 1)
        self.assertEqual(strata["two_papers"]["difference"]["net"], 6)
        self.assertEqual(strata["three_papers"]["hits"], dict(A=6, B=12, G=18, D=5))
        path = self.root / "paired.csv"
        self.assertNotIn(b"\r", path.read_bytes())
        with path.open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 96)
        self.assertEqual([r["arm"] for r in rows], list("ABGD") * 24)
        self.assertEqual(rows[3]["credited"], "1.1 1.2")
        self.assertEqual(rows[3]["stratum"], "clinical_named")
        self.assertEqual(rows[3]["repair_accepted"], "1")

    def test_windows_and_verification_are_separate(self):
        _, metrics = report.compile_report(self.root)
        fields = ("read", "reread", "reread_ref", "added", "added_ref", "union", "union_ref", "mapped",
                  "proposed", "accepted", "original_proposed", "original_accepted", "repair_proposed", "repair_accepted")
        expected = {"A": [1, 2, 1, 0, 0, 2, 1, 0, 0, 0, 0, 0, 0, 0],
                    "B": [1, 2, 1, 2, 1, 4, 2, 0, 0, 0, 0, 0, 0, 0],
                    "G": [1, 2, 1, 2, 1, 4, 2, 4, 2, 1, 2, 1, 0, 0],
                    "D": [1, 2, 1, 2, 1, 4, 2, 4, 3, 2, 2, 1, 1, 1]}
        for arm, values in expected.items():
            self.assertEqual([metrics["rows"][0][arm][k] for k in fields], values)
            self.assertEqual([metrics["totals"][arm][k] for k in fields], [24 * x for x in values])
            self.assertEqual(metrics["totals"][arm]["tokens"], 360)
            self.assertEqual(metrics["totals"][arm]["split"], 24)
        events = [dict(stage="report_merge", papers=["1"]), dict(stage="study_expand", added=["1", "2", "2"])]
        stats = report.study_stats(events, ["1", "2"])
        self.assertEqual((stats["added"], stats["added_ref"], stats["union_ref"]), (1, 1, 2))
        with self.assertRaisesRegex(ValueError, "study_check"):
            report.study_stats([dict(stage="study_check", accepted="false", repair=True)], [])

    def test_audit_cannot_change_credit(self):
        path = self.root / "support.json"
        support = json.loads(path.read_text())
        code = support["inputs"]["D"]["EXAMPLE_01"][0]
        support["reviews"][code]["result"] = dict(support="none", overreach=True)
        path.write_text(json.dumps(support))
        _, summary = report.compile_report(self.root)
        totals = summary["totals"]["D"]
        self.assertEqual((totals["supported"], totals["overreach"], totals["hits"]), (0, 24, 29))
        support["inputs"]["D"]["EXAMPLE_01"] = support["inputs"]["B"]["EXAMPLE_01"]
        path.write_text(json.dumps(support))
        with self.assertRaisesRegex(ValueError, "Stale support"):
            report.compile_report(self.root)

    def test_rejects_inconsistent_votes(self):
        path = self.root / "votes.json"
        votes = json.loads(path.read_text())
        for change in (dict(first=1), dict(second=None), dict(both=False)):
            with self.subTest(change=change):
                votes["B"]["1.1"] = dict(first=True, second=True, both=True) | change
                path.write_text(json.dumps(votes))
                with self.assertRaisesRegex(ValueError, "Invalid blind vote"):
                    report.compile_report(self.root)
        del votes["B"]["1.1"]
        path.write_text(json.dumps(votes))
        with self.assertRaisesRegex(ValueError, "target set for B"):
            report.compile_report(self.root)

    def test_rejects_wrong_cohort_or_trace(self):
        for field, value, reason in [("pmids", ["1", "2", "3"], "three-paper"),
                                    ("stratum", "basic_open", "stratum"),
                                    ("question", "Changed?", "Invalid answer")]:
            with self.subTest(field=field):
                self.gold_path.write_text(json_lines([dict(self.gold[0], **{field: value}), *self.gold[1:]]))
                with self.assertRaisesRegex(ValueError, reason):
                    report.compile_report(self.root)
        self.gold_path.write_text(json_lines(self.gold[:-1]))
        with self.assertRaisesRegex(ValueError, "24 distinct questions"):
            report.compile_report(self.root)
