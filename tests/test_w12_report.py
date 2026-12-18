"""W12 end-to-end tests with synthetic evidence and blinded duplicate answers."""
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
from scripts import w12_report as report
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w8_blind import build
from scripts.w9_support import material


def write_lines(path, items):
    path.write_text("".join(json.dumps(item) + "\n" for item in items))


def example(i):
    pmids = list("12" if (i - 1) % 6 < 2 else "123")
    kind = ("clinical_named", "clinical_open", "basic_open")[(i - 1) // 6]
    conflicts = [dict(left="n1", right="n2", text="Different outcomes.")] if i % 2 else []
    return dict(qid=f"EXAMPLE_{i:02d}", stratum=kind, question=f"Question {i}?", pmids=pmids,
                nuggets=[dict(id=f"n{j+1}", text=f"Target {j+1}.", source_pmid=pmids[j % len(pmids)])
                         for j in range(4)], conflicts=conflicts, contrast_reason="Test contrast.")


def trace_for(g, arm):
    events = [dict(stage="focus_papers", pool=list("1234")), dict(stage="select", pool=["1"]),
              dict(stage="focus_write", usage=dict(prompt=12, completion=3)),
              dict(stage="report_merge", papers=["2", "4"])]
    if arm != "A":
        events.append(dict(stage="scope_selection", papers=[] if arm == "R" else ["1", "2"]))
    name = "A" if arm == "R" else arm
    return dict(qid=g["qid"], question=g["question"], events=events,
                cost=dict(prompt_tokens=12, completion_tokens=3, llm_calls=1),
                docs={k: dict(pmid=k, title="Paper " + k, abstract="Observed.") for k in "1234"},
                answer=[dict(text=f"Result {name}.", spans=["s"])],
                spans=dict(s=dict(key="1", text="Observed.")))


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "locked").mkdir()
        (self.root / "relations").mkdir()
        gold = [example(i) for i in range(1, 19)]
        write_lines(self.root / "locked/gold.jsonl", gold)
        cfg = load_config("configs/judge_v2.toml")["llm"]
        inputs, reviews, votes, runs = {}, {}, {}, {}
        for arm in "ARFTG":
            path = runs[arm] = self.root / "run" / arm
            (path / "traces").mkdir(parents=True)
            inputs[arm], votes[arm], answers = {}, {}, []
            for i, g in enumerate(gold, 1):
                qid = g["qid"]
                trace = trace_for(g, arm)
                (path / "traces" / f"{qid}.json").write_text(json.dumps(trace))
                answers.append(export.render(SimpleNamespace(**trace), "team", "test"))
                code = digest([cfg, SUPPORT, LABELS, material(trace, trace["answer"][0])])
                inputs[arm][qid] = [code]
                reviews[code] = dict(result=dict(support="full", overreach=False))
                hits = dict(A=1, R=1, F=2, T=3, G=2 if i <= 6 else 1)[arm]
                for j in range(1, 5):
                    votes[arm][f"{i}.{j}"] = dict(first=j <= hits or j == 4, second=j <= hits, both=j <= hits)
            write_lines(path / "answers.jsonl", reversed(answers))
            (path / "manifest.json").write_text(json.dumps(dict(n=18, errors=[])))
        (self.root / "support.json").write_text(json.dumps(dict(inputs=inputs, reviews=reviews)))
        (self.root / "votes.json").write_text(json.dumps(votes))
        self.key = {i: names for i, (_, names) in build(gold, runs, 781342).items()}
        (self.root / "key.json").write_text(json.dumps(self.key))
        for reader in "ab":
            for batch in range(1, 4):
                part = {}
                for i in range(6 * batch - 5, 6 * batch + 1):
                    labels = dict(A="wrong", F="none", T="none", G="none")
                    if i % 2:
                        labels.update(A="hit", F="wrong", G="hit" if reader == "a" or i == 1 else "none")
                    part[str(i)] = {alias: dict(label=labels[names[0]], why=f"Reader {reader}.")
                                    for alias, names in self.key[str(i)].items()}
                (self.root / "relations" / f"{reader}{batch}.json").write_text(json.dumps(part))

    def test_cli(self):
        with redirect_stdout(io.StringIO()) as out:
            report.main([str(self.root)])
        metrics = json.loads((self.root / "summary.json").read_text())
        page = json.loads((self.root / "w12.json").read_text())
        self.assertEqual(json.loads(out.getvalue()), {k: v for k, v in metrics.items() if k != "rows"})
        self.assertEqual(page["primary"], metrics["pairs"]["G-A"])
        self.assertEqual(page["primary"], dict(net=6, gained=6, lost=0, wtl=[6, 12, 0],
                                               p=1/32, leave_one_out=[5, 6]))
        self.assertEqual({k: p["net"] for k, p in metrics["pairs"].items()},
                         {"G-A": 6, "G-F": -12, "G-T": -30, "F-R": 18, "R-A": 0, "F-A": 18, "T-A": 36})
        self.assertEqual({k: v["n"] for k, v in metrics["strata"].items()},
                         dict(clinical_named=6, clinical_open=6, basic_open=6, open=12,
                              two_papers=6, three_papers=12, positive=9, negative=9))
        card = page["questions"][2]
        self.assertEqual(card["conflicts"], example(3)["conflicts"])
        self.assertEqual(card["contrast_reason"], "Test contrast.")
        self.assertEqual(card["arms"]["G"]["relation"], "wrong")
        self.assertEqual(card["arms"]["G"]["readers"]["a"], dict(label="hit", why="Reader a."))
        self.assertEqual(card["arms"]["A"]["readers"], card["arms"]["R"]["readers"])
        self.assertEqual(metrics["readers"]["a"]["G"], dict(hits=42, tp=9, fp=0, fn=0))
        self.assertEqual(metrics["readers"]["b"]["G"], dict(hits=24, tp=1, fp=0, fn=8))
        expected = dict(A=(9, 9, 0, 18), R=(9, 9, 0, 0), F=(0, 9, 9, 36), T=(0, 0, 9, 36), G=(1, 8, 8, 36))
        for arm, values in expected.items():
            totals = metrics["totals"][arm]
            self.assertEqual(tuple(totals[k] for k in ("tp", "fp", "fn", "window_ref")), values)
            self.assertEqual((totals["calls"], totals["tokens"], totals["old_ref"]), (18, 270, 18))
            self.assertNotIn("relation", totals)
            self.assertNotIn("credited", totals)
        with (self.root / "paired.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["arm"] for r in rows], list("ARFTG") * 18)
        self.assertEqual((rows[4]["credited"], rows[4]["relation"]), ("1.1 1.2", "hit"))
        self.assertEqual((rows[14]["fp"], rows[14]["fn"]), ("1", "1"))

    def test_reject_invalid_inputs(self):
        alias = next(iter(self.key["2"]))
        for name, edit, message in [
            ("relations/a1.json", lambda x: x["2"][alias].update(label="hit"), "Invalid relation"),
            ("relations/a1.json", lambda x: x["2"][alias].update(why=" "), "Invalid relation"),
            ("relations/a1.json", lambda x: x["2"][alias].update(label="partial"), "Invalid relation"),
            ("relations/b1.json", lambda x: x["2"].pop(alias), "aliases"),
            ("relations/b1.json", lambda x: x.pop("2"), "questions"),
            ("relations/b1.json", lambda x: x.update({"7": {}}), "duplicate"),
            ("key.json", lambda x: x["2"][alias].append("G"), "answer key"),
            ("votes.json", lambda x: x["T"]["1.2"].update(both=False), "blind vote"),
            ("support.json", lambda x: x["inputs"]["A"].update(EXAMPLE_01=["bad"]), "Stale support"),
            ("run/A/traces/EXAMPLE_01.json", lambda x: x["cost"].update(llm_calls=5), "call count"),
        ]:
            with self.subTest(name=name, message=message):
                path = self.root / name
                original = path.read_text()
                data = json.loads(original)
                edit(data)
                path.write_text(json.dumps(data))
                with self.assertRaisesRegex(ValueError, message):
                    report.compile_report(self.root)
                path.write_text(original)
