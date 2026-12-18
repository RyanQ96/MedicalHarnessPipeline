"""Exercise W13 from synthetic, cited responses through both review stages."""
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
from scripts import w13_relations, w13_report
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w8_blind import build
from scripts.w9_support import material
from tests.test_w12_report import example, trace_for, write_lines


def branch(g, arm, i):
    # All six answers differ on Q1. The last two checkpoints coincide thereafter.
    name = "D" if arm == "E" and i > 1 else arm
    trace = trace_for(g, name)
    trace["answer"][0]["text"] = f"Observation {name} at {i}."
    events = trace["events"]
    if arm == "B":
        events.append(dict(stage="policy", chosen=dict(kind="SEARCH_FACET", target="study")))
    if arm in "VCDE":
        events.append(dict(stage="pair_check", usage=dict(prompt=9, completion=1)))
    for n in range(1, dict(C=1, D=2, E=4).get(arm, 0) + 1):
        events.append(dict(stage="policy_decision", round=n, action="read", target=["1"],
                           reason="Missing result.", usage=dict(prompt=4, completion=1), raw="omit"))
        events.append(dict(stage="policy_edit", round=n, accepted=n <= 2, reason="Checked."))
    usage = [e["usage"] for e in events if e.get("usage")]
    trace["cost"] = dict(prompt_tokens=sum(u["prompt"] for u in usage),
                         completion_tokens=sum(u["completion"] for u in usage), llm_calls=len(usage))
    return trace


def hits(arm, i):
    if arm == "A" and i <= 6:
        return set()
    if arm == "B" or (arm == "C" and i <= 6):
        return {1, 2}
    if arm in "DE":
        if i <= 6:
            return {1, 2, 3}
        if i == 7:
            return {2}
    return {1}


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
        for arm in "ABVCDE":
            path = runs[arm] = self.root / "run" / arm
            (path / "traces").mkdir(parents=True)
            inputs[arm], votes[arm], answers = {}, {}, []
            for i, g in enumerate(gold, 1):
                qid = g["qid"]
                t = branch(g, arm, i)
                (path / "traces" / f"{qid}.json").write_text(json.dumps(t))
                answers.append(export.render(SimpleNamespace(**t), "team", "test"))
                code = digest([cfg, SUPPORT, LABELS, material(t, t["answer"][0])])
                inputs[arm][qid] = [code]
                partial = i == 7 and arm in "DE"
                reviews[code] = dict(result=dict(support="partial" if partial else "full", overreach=partial))
                for j in range(1, 5):
                    hit = j in hits(arm, i)
                    votes[arm][f"{i}.{j}"] = dict(first=hit or j == 4, second=hit, both=hit)
            write_lines(path / "answers.jsonl", reversed(answers))
            (path / "manifest.json").write_text(json.dumps(dict(n=18, errors=[])))
        (self.root / "support.json").write_text(json.dumps(dict(inputs=inputs, reviews=reviews)))
        (self.root / "votes.json").write_text(json.dumps(votes))
        self.packets = build(gold, runs, 781342)
        key = {i: names for i, (_, names) in self.packets.items()}
        (self.root / "key.json").write_text(json.dumps(key))
        for reader in "ab":
            for batch in range(1, 4):
                part = {}
                for i in range(6 * batch - 5, 6 * batch + 1):
                    label = "none"
                    if i == 2:
                        label = "wrong"
                    elif i % 2 and (reader == "a" or i > 1):
                        label = "hit"
                    part[str(i)] = {alias: dict(label=label if names[0] in "DE" else "none", why="Test.")
                                    for alias, names in key[str(i)].items()}
                (self.root / "relations" / f"{reader}{batch}.json").write_text(json.dumps(part))

    def test_report(self):
        with redirect_stdout(io.StringIO()):
            w13_report.main([str(self.root)])
        summary = json.loads((self.root / "summary.json").read_text())
        page = json.loads((self.root / "w13.json").read_text())
        for field in ("totals", "pairs", "strata"):
            self.assertEqual(page[field], summary[field])
        self.assertEqual(page["primary"], summary["pairs"]["D-V"])
        primary = page["primary"]
        self.assertEqual((primary["net"], primary["gained"], primary["lost"]), (12, 13, 1))
        self.assertEqual((primary["wtl"], primary["p"], primary["leave_one_out"]), ([6, 12, 0], 1/32, [10, 12]))
        self.assertEqual((primary["cost_ratio"], primary["call_ratio"]), (35/25, 4/2))
        self.assertEqual(primary["f1_delta"], 16/19)
        self.assertAlmostEqual(primary["support_delta"], -1/18)
        self.assertEqual({k: p["net"] for k, p in summary["pairs"].items()},
                         {"D-V": 12, "D-A": 18, "V-A": 6, "B-A": 24, "C-V": 6, "D-C": 6, "E-D": 0})
        self.assertEqual(page["strata"]["clinical_named"]["difference"]["net"], 12)
        self.assertEqual(page["pairs"]["E-D"]["p"], 1)
        d = page["totals"]["D"]
        self.assertEqual((d["tp"], d["fp"], d["fn"], d["f1"]), (8, 2, 1, 16/19))
        self.assertEqual((d["hits"], d["split"], d["support_rate"], d["overreach"]), (30, 18, 17/18, 1))
        self.assertEqual(summary["readers"]["a"]["D"], dict(hits=48, tp=9, fp=1, fn=0))
        self.assertEqual(summary["readers"]["b"]["D"], dict(hits=30, tp=8, fp=1, fn=1))
        arms = page["questions"][6]["arms"]
        self.assertEqual((arms["D"]["overreach"], arms["D"]["calls"]), (1, 4))
        self.assertEqual(arms["D"]["readers"], arms["E"]["readers"])
        self.assertEqual(arms["V"]["actions"], [])
        self.assertEqual(arms["B"]["actions"], [dict(stage="policy_decision", action="SEARCH_FACET",
                                                    reason="", round=1, target="study")])
        self.assertEqual(arms["D"]["actions"], arms["E"]["actions"][:4])
        self.assertEqual(arms["D"]["actions"][0], dict(stage="policy_decision", action="read",
                                                       reason="Missing result.", round=1, target=["1"]))
        self.assertEqual(arms["E"]["actions"][-1], dict(stage="policy_edit", accepted=False,
                                                        reason="Checked.", round=4))
        prompts = {p["name"] for p in page["prompts"]}
        self.assertTrue({"scope_synthesis._RELATE", "evidence_policy._DECIDE", "evidence_policy._ADMIT",
                         "study_binding._VERIFY", "pair_grounding._SIDE"} <= prompts)
        with (self.root / "paired.csv").open(newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["arm"] for r in rows], list("ABVCDE") * 18)
        self.assertEqual((rows[4]["credited"], rows[4]["fp"], rows[4]["fn"]), ("1.1 1.2 1.3", "1", "1"))

    def test_prepare_relations(self):
        out = self.root / "blind"
        w13_relations.main([str(self.root), str(out)])
        self.assertEqual(len(list(out.iterdir())), 18)
        for i, (doc, _) in self.packets.items():
            g = example(int(i))
            self.assertEqual(json.loads((out / f"q{i}.json").read_text()),
                             dict(doc, reference=g["conflicts"], rationale=g["contrast_reason"]))

    def test_reject_incomplete_reviews_and_alias_drift(self):
        out = self.root / "blind"
        for name, edit, error in [
            ("votes.json", lambda x: x["E"]["1.1"].pop("second"), "blind vote"),
            ("votes.json", lambda x: x.pop("V"), "arms"),
            ("key.json", lambda x: x["18"].pop("A"), "Alias drift"),
        ]:
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_text()
                data = json.loads(original)
                edit(data)
                path.write_text(json.dumps(data))
                with self.assertRaisesRegex(ValueError, error):
                    w13_relations.main([str(self.root), str(out)])
                self.assertFalse(out.exists())
                path.write_text(original)
