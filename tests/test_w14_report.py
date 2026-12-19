"""Exercise W14 support, anonymous packets and the report with synthetic traces."""
from contextlib import redirect_stdout
import csv
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import export, result_memory
from scripts import w9_support, w14_relations, w14_report
from scripts.w8_blind import build
from tests.test_w12_report import example, trace_for, write_lines

ARMS = ("A", "B1", "B2", "C1", "C2", "D1", "D2", "E1", "E2")


def branch(g, arm, i):
    # D and E stop at the second step on Q18, sharing the prior answer's alias.
    name = arm[0] + "1" if i == 18 and arm[0] in "DE" else arm
    t = trace_for(g, name)
    t["spans"].update(t=dict(key="1", text="Observed"), u=dict(key="2", text="Observed."))
    t["answer"] = [dict(text=f"Observation {name} at {i}.", spans=["s", "t"])]
    if arm.startswith("E"):
        t["answer"].append(dict(text=f"Comparison at {i}.", spans=["s", "u"]))
    if arm == "B2":
        t["answer"] = []
    draft = ["Initial observation."]
    events = t["events"]
    events.insert(0, dict(stage="compose", answer=[dict(text=draft[0])]))
    rounds = 0 if arm == "A" else int(arm[-1])
    for n in range(1, rounds + 1):
        stop = n == 2 and i == 18 and arm[0] in "DE"
        if not stop:
            draft = [f"Revision {n}."]
            events.append(dict(stage="compose", usage=dict(prompt=4, completion=1),
                               answer=[dict(text=draft[0])]))
        events.append(dict(stage="w14_step", round=n, action="STOP" if stop else "REWRITE",
                           target="", new_docs=0, new_spans=0, hints=not stop and arm[0] in "CE",
                           prompt=0 if stop else 4, changed=not stop, draft=draft, evidence=["s"]))
    usage = [e["usage"] for e in events if e.get("usage")]
    t["cost"] = dict(prompt_tokens=sum(u["prompt"] for u in usage),
                     completion_tokens=sum(u["completion"] for u in usage), llm_calls=len(usage))
    return t


def review(llm, prompt, payload, schema):
    partial = payload["sentence"] == "Comparison at 7."
    citations = {ref + "_contributes": True for ref in payload["excerpts"]}
    return (dict(support="partial" if partial else "full", overreach=partial, reason="Test.", **citations),
            dict(prompt=123, completion=1))


class ReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "locked").mkdir()
        (self.root / "relations").mkdir()
        gold = [example(i) for i in range(1, 19)]
        write_lines(self.root / "locked/gold.jsonl", gold)
        runs, votes = {}, {}
        for arm in ARMS:
            path = runs[arm] = self.root / "run" / arm
            (path / "traces").mkdir(parents=True)
            votes[arm], answers = {}, []
            for i, g in enumerate(gold, 1):
                t = branch(g, arm, i)
                (path / "traces" / (g["qid"] + ".json")).write_text(json.dumps(t))
                answers.append(export.render(SimpleNamespace(**t), "team", "test"))
                hits = {1} if t["answer"] else set()
                if arm == "E2" and i <= 7:
                    hits = {1, 2} if i <= 6 else {2}
                for j in range(1, 5):
                    votes[arm][f"{i}.{j}"] = dict(first=j in hits or (j == 4 and bool(hits)), second=j in hits)
            write_lines(path / "answers.jsonl", reversed(answers))
            (path / "manifest.json").write_text(json.dumps(dict(n=18, errors=[])))
        (self.root / "votes.json").write_text(json.dumps(votes))
        self.packets = build(gold, runs, 781342, allow_empty=True)
        key = {i: names for i, (_, names) in self.packets.items()}
        (self.root / "key.json").write_text(json.dumps(key))
        for reader in "ab":
            for batch in range(1, 4):
                part = {}
                for i in range(6 * batch - 5, 6 * batch + 1):
                    label = "hit" if i % 2 and (i != 1 or reader == "a") else "none"
                    if i == 2:
                        label = "wrong"
                    part[str(i)] = {alias: dict(label=label if "E2" in names else "none", why="Test.")
                                    for alias, names in key[str(i)].items()}
                (self.root / "relations" / f"{reader}{batch}.json").write_text(json.dumps(part))

    def support(self):
        path = self.root / "support.json"
        argv = ["w9_support", "--arms", "W14", "--run", str(self.root / "run"), "--out", str(path),
                "--workers", "1"]
        with (patch("sys.argv", argv), patch.object(w9_support, "LLM"),
              patch.object(w9_support, "ask", review), redirect_stdout(io.StringIO())):
            w9_support.main()
        self.assertEqual(tuple(json.loads(path.read_text())["inputs"]), ARMS)

    def test_report(self):
        self.support()
        with redirect_stdout(io.StringIO()):
            w14_report.main([str(self.root)])
        summary = json.loads((self.root / "summary.json").read_text())
        page = json.loads((self.root / "w14.json").read_text())
        for field in ("totals", "pairs", "strata"):
            self.assertEqual(page[field], summary[field])
        self.assertEqual(set(page["pairs"]), {
            "B1-A", "B2-A", "C1-A", "C2-A", "D1-A", "D2-A", "E1-A", "E2-A",
            "C1-B1", "D1-B1", "E1-B1", "D1-C1", "E1-C1", "E1-D1",
            "C2-B2", "D2-B2", "E2-B2", "D2-C2", "E2-C2", "E2-D2",
            "B2-B1", "C2-C1", "D2-D1", "E2-E1",
        })
        primary = page["primary"]
        self.assertEqual(primary, summary["pairs"]["E2-A"])
        self.assertEqual((primary["net"], primary["gained"], primary["lost"]), (6, 7, 1))
        self.assertEqual((primary["wtl"], primary["p"], primary["leave_one_out"]), ([6, 12, 0], 1/32, [5, 6]))
        self.assertEqual((primary["cost_ratio"], primary["call_ratio"]), ((25 * 17 + 20) / 270, 53/18))
        self.assertEqual(primary["f1_delta"], 16/19)
        self.assertAlmostEqual(primary["support_delta"], -1/36)
        self.assertEqual(page["strata"]["clinical_named"]["difference"]["net"], 6)
        self.assertEqual(page["strata"]["negative"]["fp"]["E2"], 1)
        self.assertEqual(page["strata"]["positive"]["n"], 9)

        e = page["totals"]["E2"]
        self.assertEqual((e["tp"], e["fp"], e["fn"], e["false_alarms"], e["f1"]), (8, 2, 1, 1, 16/19))
        self.assertEqual((e["hits"], e["split"], e["support_rate"], e["overreach"]), (24, 18, 35/36, 1))
        self.assertEqual((e["single_sentences"], e["single_supported"], e["single_overreach"]), (18, 18, 0))
        self.assertEqual((e["multi_sentences"], e["multi_supported"], e["multi_overreach"]), (18, 17, 1))
        self.assertEqual(e["multi_support_rate"], 17/18)
        self.assertEqual(summary["readers"]["a"]["E2"], dict(hits=42, tp=9, fp=1, fn=0))
        self.assertEqual(summary["readers"]["b"]["E2"], dict(hits=24, tp=8, fp=1, fn=1))
        self.assertIsNone(page["totals"]["A"]["multi_support_rate"])
        self.assertEqual(page["totals"]["B2"]["empty"], 18)
        self.assertIsNone(page["totals"]["B2"]["support_rate"])
        self.assertIsNone(page["pairs"]["B2-B1"]["support_delta"])

        arms = page["questions"][6]["arms"]
        self.assertEqual(arms["A"]["rounds"], [])
        self.assertEqual(arms["E2"]["initial"], ["Initial observation."])
        self.assertEqual(arms["E2"]["rounds"][:1], arms["E1"]["rounds"])
        self.assertFalse(arms["E2"]["answer"][0]["cross"])
        self.assertEqual(arms["E2"]["answer"][1], dict(text="Comparison at 7.", refs=["s", "u"],
                         cross=True, support="partial", reason="Test.", overreach=True))
        last = page["questions"][-1]["arms"]
        self.assertEqual(last["E2"]["readers"], last["E1"]["readers"])
        self.assertEqual(last["E2"]["rounds"][-1], dict(round=2, action="STOP", target="", new_docs=0,
                         new_spans=0, hints=False, prompt=0, changed=False, draft=["Revision 1."]))
        prompts = {p["name"]: p["text"] for p in page["prompts"]}
        self.assertTrue({"Initial synthesis", "prompts.PRECISE", "scope_synthesis._RELATE", "study_binding._VERIFY",
                         "result_memory._VIEW_GUIDE"} <= prompts.keys())
        self.assertIn(result_memory._READ, prompts.values())
        self.assertFalse(any(k.startswith(("evidence_policy.", "pair_grounding.")) for k in prompts))
        with (self.root / "paired.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["arm"] for r in rows], list(ARMS) * 18)
        self.assertEqual((rows[8]["credited"], rows[8]["fp"], rows[8]["false_alarms"]), ("1.1 1.2", "1", "0"))

    def test_relations(self):
        out = self.root / "blind"
        w14_relations.main([str(self.root), str(out)])
        self.assertEqual(len(list(out.iterdir())), 18)
        for i, (doc, _) in self.packets.items():
            g = example(int(i))
            self.assertEqual(json.loads((out / f"q{i}.json").read_text()),
                             dict(doc, reference=g["conflicts"], rationale=g["contrast_reason"]))

    def test_incomplete_vote_bars_relation_packets(self):
        path = self.root / "votes.json"
        votes = json.loads(path.read_text())
        del votes["E2"]["1.3"]["second"]
        path.write_text(json.dumps(votes))
        out = self.root / "blind"
        with self.assertRaisesRegex(ValueError, "blind vote"):
            w14_relations.main([str(self.root), str(out)])
        self.assertFalse(out.exists())
