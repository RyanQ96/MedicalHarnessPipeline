import csv
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from medharness import evaluate
from scripts.demo_funnel import locate, probe, resolve, views


class DemoFunnelTests(unittest.TestCase):
    def setUp(self):
        self.t = SimpleNamespace(qid="q", docs={}, events=[dict(stage="select", spans=[])], answer=[], spans={})
        self.pubmed = Mock()
        self.pubmed.get.return_value = {"abstract": "One. Two."}
        self.pmc = Mock()
        self.pmc.get.return_value = {"pmid": "1", "text": "Longer. Two."}

    def test_distinguishes_paper_text_window_and_citation(self):
        self.assertEqual(locate(self.t, "1", "Two.", views(self.t))[0], "missing_paper")
        self.t.docs["1"] = dict(abstract="One.", passages={})
        self.assertEqual(locate(self.t, "1", "Two.", views(self.t))[0], "missing_text")
        self.t.docs["1"]["passages"]["PMC2:0"] = {"text": "Longer. Two."}
        self.t.spans["wrong"] = dict(key="9", text="Two.")
        self.t.answer = [dict(spans=["wrong"])]
        self.assertEqual(locate(self.t, "1", "Two.", views(self.t))[0], "outside_window")
        self.t.spans["right"] = dict(key="1", text="Longer. Two.")
        self.t.events[0]["spans"] = ["right"]
        self.assertEqual(locate(self.t, "1", "Two.", views(self.t))[0], "visible_only")
        self.t.answer = [dict(spans=["right"])]
        self.assertEqual(locate(self.t, "1", "Two.", views(self.t))[0], "cited")

    def test_earliest_loss_among_required_sentences(self):
        self.t.docs["1"] = dict(abstract="Two.", passages={})
        self.t.spans["right"] = dict(key="1", text="Two.")
        self.t.answer = [dict(spans=["right"])]
        fact = {"id": "n"}
        sources = {"1#a0": ("1", "One."), "PMC2:0.s1": ("1", "Two.")}
        row = dict(scope="partial", spans=" ".join(sources), note="",
                   hash=evaluate.digest(["q", fact, sources])[:16])
        result = probe(row, fact, self.t, self.pubmed, self.pmc, views(self.t))
        self.assertEqual(result["stage"], "missing_text")
        self.assertEqual(result["sources"]["PMC2:0.s1"], "cited")
        with self.assertRaisesRegex(ValueError, "Stale"):
            probe(row, dict(id="n", text="changed"), self.t, self.pubmed, self.pmc, views(self.t))

    def test_incomplete_read_and_independently_retained_citations(self):
        self.t.events = [
            dict(stage="select", spans=["1", "2", "3"]),
            dict(stage="focus_read", visible=["1", "2"], findings=[dict(spans=["1"])]),
            dict(stage="focus_write", answer=[]),
        ]
        self.t.answer = [dict(spans=["4"])]
        self.assertEqual(views(self.t), dict(visible={"1", "2"}, extracted={"1"},
                                             proposed=set(), cited={"4"}))

    def test_rejects_missing_and_invalid_sources(self):
        for sid in ("1#a2", "1#a-1", "PMC2:0.s4"):
            with self.assertRaises(ValueError):
                resolve(sid, self.pubmed, self.pmc)
        self.pmc.get.return_value = None
        with self.assertRaises(ValueError):
            resolve("PMC2:0.s1", self.pubmed, self.pmc)

    def test_one_probe_per_demo_fact_without_modifying_gold(self):
        root = Path(__file__).parents[1]
        with (root / "docs/results/2026-12-16-w4-source-probes.csv").open(encoding="utf-8") as file:
            probes = list(csv.DictReader(file))
        gold = evaluate.read_jsonl(root / "eval/demo_gold_v2.jsonl")
        self.assertCountEqual([(r["qid"], r["id"]) for r in probes],
                              [(g["qid"], f["id"]) for g in gold for f in g["nuggets"]])
        for r in probes:
            self.assertIn(r["scope"], ("direct", "partial", "unlocated"))
            self.assertEqual(bool(r["spans"]), r["scope"] != "unlocated")
            self.assertRegex(r["hash"], "^[0-9a-f]{16}$")
