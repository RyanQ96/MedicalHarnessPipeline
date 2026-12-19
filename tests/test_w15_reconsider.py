"""Model-free checks for the opt-in path and the measurements used in W15."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import reconsider as rc
from medharness.cli import load_config
from medharness.pipeline import State
from scripts.w15_challenge import counts, read
from scripts.w15_score import summarize


class ReconsiderTests(unittest.TestCase):
    def setUp(self):
        self.h = SimpleNamespace(cfg=load_config("configs/w15_recheck.toml"), llm=object())
        self.s = State("x", "How many individuals enrolled? What was the outcome?")
        self.s.docs["p"] = dict(title="People enrolled in the trial.", year=2022)
        self.s.spans = {
            "e": dict(id="e", text="The study enrolled 32 adults.", key="p", view="abstract"),
            "t": dict(id="t", text=self.s.docs["p"]["title"], key="p", view="title")}
        self.row = dict(text="The study enrolled 32 adults.", spans=["e"])
        self.s.events = [dict(stage="scope_pool", candidates={"C1": self.row}, eligible=["C1"])]
        for stage in ("scope_revision", "scope_appeal"):
            self.s.events.append(dict(stage=stage, response=dict(violations=[dict(id="C1", reason="missing")])))

    def answer(self, **overrides):
        outputs = dict(recheck_source=dict(supported=True), recheck_scope=dict(request=1, line=1),
                       recheck_novel=dict(decision="add"), recheck_limits=dict(compatible=True))
        outputs.update(overrides)

        def call(s, llm, stage, system, data, schema, limit):
            if stage == "recheck_source":
                self.assertEqual(set(data), {"claim", "evidence"})
            if stage == "recheck_scope":
                self.assertNotIn("retained", data)
                self.assertEqual(len(data["requests"]), 2)
            return outputs[stage]
        return patch.object(rc.synth, "_call", side_effect=call)

    def test_preserves_old_rows_and_adds_verbatim_title(self):
        self.s.answer = [dict(text="An earlier result.", spans=["e"])]
        self.s.evidence = ["e"]
        old = self.s.answer
        with self.answer():
            rc.run(self.h, self.s)
        self.assertEqual(self.s.answer, old + [dict(text=self.row["text"], spans=["e", "t"])])
        self.assertEqual(self.s.evidence, ["e", "t"])
        self.assertEqual(self.row["spans"], ["e"])
        self.assertTrue(any(e.get("span") == "e" and e["request"].endswith("enrolled?")
                            for e in self.s.events))

    def test_veto_leaves_no_added_references(self):
        for reply in ({}, dict(compatible=False)):
            with self.answer(recheck_limits=reply):
                rc.run(self.h, self.s)
            self.assertEqual(self.s.answer, [])
            self.assertEqual(self.s.evidence, [])

    def test_no_proof_no_rescue(self):
        for response in ({}, dict(request=0, line=1), dict(request=3, line=1), dict(request=True, line=1),
                         dict(request=1, line=2), dict(request=1, line=-1)):
            with self.answer(recheck_scope=response):
                rc.run(self.h, self.s)
            self.assertFalse(self.s.answer)
        with self.answer(recheck_source={}):
            rc.run(self.h, self.s)
        self.assertFalse(self.s.answer)

    def test_global_date_and_single_report(self):
        self.s.question = "Which studies published in 2023 reported the result?"
        self.assertEqual(list(rc.menu(self.h, self.s)["available"]), [rc.STOP])
        self.s.question = "Which reports published since 2020 studied this issue?"
        self.assertIn(rc.CHECK, rc.menu(self.h, self.s)["available"])
        self.s.spans["x"] = dict(self.s.spans["e"], key="other")
        self.row["spans"].append("x")
        self.assertFalse(rc.verify(self.h, self.s, self.row)["accept"])
        self.assertEqual(list(rc.menu(self.h, self.s)["available"]), [rc.STOP])

    def test_guard_blocks_invented_value_and_repetition(self):
        with self.answer():
            row = dict(self.row, text="The study enrolled 320 adults.")
            self.assertFalse(rc.verify(self.h, self.s, row)["support"])
            self.s.answer = [self.row]
            self.assertFalse(rc.verify(self.h, self.s, self.row)["accept"])
        self.s.answer = [dict(self.row, text="Thirty-two adults enrolled.")]
        with self.answer(recheck_novel=dict(decision="duplicate")):
            rc.run(self.h, self.s)
        self.assertEqual(len(self.s.answer), 1)

    def test_only_double_veto_for_recheck_and_safe_stop(self):
        self.s.events.pop()
        menu = rc.menu(self.h, self.s)
        self.assertNotIn(rc.CHECK, menu["available"])
        self.assertEqual(rc.choose(self.h, self.s, menu, "check"), rc.STOP)
        self.assertEqual(rc.choose(self.h, self.s, menu, "rule"), rc.WRITE)
        with self.answer(reconsider_choice={"action": rc.CHECK}):
            self.assertEqual(rc.choose(self.h, self.s, menu, "model"), rc.STOP)
        with self.assertRaises(ValueError):
            rc.execute(self.h, self.s, menu, rc.CHECK)
        self.h.cfg["focus"]["max_sentences"] = 0
        self.assertEqual(list(rc.menu(self.h, self.s)["available"]), [rc.STOP])
        self.assertNotIn("reconsider", load_config("configs/w12_candidate.toml"))


class MeasurementTests(unittest.TestCase):
    def test_frozen_scores_and_paired_actions(self):
        root = Path("docs/results/w15")
        rows, stats = summarize(root)
        self.assertEqual(len(rows), 54 * 8)
        self.assertEqual(stats, json.loads((root/"summary.json").read_text()))
        for group in ("transfer", "confirm"):
            d = root/group
            preds, labels = read(d/"predictions.jsonl"), read(d/"key.jsonl")
            self.assertEqual(counts(preds, labels), json.loads((d/"score.json").read_text()))
            self.assertEqual(read(d/"items.jsonl").keys(), labels.keys())
            self.assertTrue(all(not r.get("confirmed_accept") or r["accept"] for r in preds.values()))
