"""Offline invariants for the W16 evidence presentation and constrained edits."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import condition_graph as graph
from medharness.cli import load_config
from medharness.pipeline import Harness, State


class GraphTest(unittest.TestCase):
    def setUp(self):
        self.s = State("id", "Which trial found a benefit and how was response defined?")
        self.h = SimpleNamespace(cfg=load_config("configs/w16_candidate.toml"), llm=object())
        for p in ("a", "b"):
            for i, text in enumerate(["A randomized treatment study.",
                                      "Response was defined as a reduction of at least 40% in symptoms.",
                                      "Results: The relative risk of response was 2.1."]):
                sid = p+str(i)
                self.s.spans[sid] = dict(id=sid, key=p, view="abstract" if i else "title", text=text)
            self.s.events.append(dict(stage="study_map", key=p, sources=[p+str(i) for i in range(3)],
                                      edges={"identity": [p+"0"]},
                                      findings=[dict(result=[p+"2"], bindings={"conditions": [p+"1"]})]))
            self.s.answer.append(dict(text="The relative risk of response was 2.1.", spans=[p+"2"]))
        self.s.answer.append(dict(text="The studies agreed.", spans=["a2", "b2"]))
        self.graph = graph.memory(self.s)
        self.lines = {v: k for k, v in self.graph["spans"].items()}
        self.edit = dict(finding="F1", placement="after", anchor="response",
                         phrase="(defined as a reduction of at least 40% in symptoms)",
                         evidence=[self.lines["a1"]])

    def test_identical_lines_and_relations(self):
        raw, table, edge, planned = [graph.present(self.graph, v) for v in "RBCD"]
        self.assertEqual(set(raw["findings"]), {"F1", "F2"})
        for other in (table, edge, planned):
            self.assertEqual(other["lines"], raw["lines"])
            self.assertEqual(other["findings"], raw["findings"])
        self.assertEqual(edge, planned)
        self.assertNotIn("edges", raw)
        self.assertNotIn("fields", raw)
        triples = [(owner, role, line) for owner, fields in table["fields"].items()
                   for role, lines in fields.items() for line in lines]
        self.assertCountEqual(triples, edge["edges"])
        self.assertIn(("F1", "conditions", self.lines["a1"]), triples)
        self.assertIn(("P2", "definition", self.lines["b1"]), triples)

    def test_cross_paper_rejected_even_if_text_identical(self):
        for ids in ([self.lines["b1"]], ["L99"], []):
            with self.subTest(ids=ids):
                out, flags = graph.validate(self.h, self.s, self.graph, "F1", dict(self.edit, evidence=ids))
                self.assertIsNone(out)
                self.assertEqual(flags, ["missing_or_foreign_link"])
        self.s.events[0]["sources"].append("b1")
        with self.assertRaises(ValueError):
            graph.memory(self.s)

    def test_reject_ambiguous_anchor_and_unsupported_year(self):
        before = "At day 30, response was 20% and response was reported."
        self.assertIsNone(graph.insert(before, self.edit))
        self.assertIsNone(graph.insert(before, dict(self.edit, placement="prefix", phrase="In the 2016 study")))
        self.assertIsNone(graph.insert(before, dict(self.edit, placement="prefix", phrase="From L7")))

    def test_no_question_in_verification_and_immutable_comparison(self):
        old = list(self.s.answer)
        def fake(state, model, stage, system, data, schema, limit):
            if stage == "binding_coverage":
                return {"gaps": [{"finding": "F1", "missing": "endpoint definition"}]}
            if stage == "binding_write":
                self.assertEqual(data["gaps"][0]["finding"], "F1")
                return {"edits": [self.edit, dict(self.edit, finding="F3")]}
            self.assertEqual(stage, "binding_check")
            self.assertEqual(set(data), {"original", "revision", "evidence"})
            self.assertEqual(len(data["evidence"]), 2)
            return {"supported": True}

        with patch.object(graph.synth, "_call", side_effect=fake):
            graph.update(self.h, self.s, "D")
        self.assertEqual(self.s.answer[1:], old[1:])
        self.assertEqual(self.s.answer[0]["spans"], ["a2", "a1"])
        self.assertIn("response (defined as a reduction of at least 40% in symptoms) was 2.1",
                      self.s.answer[0]["text"])

    def test_incomplete_verification_never_edits(self):
        with patch.object(graph.synth, "_call", return_value={}):
            row, flags = graph.validate(self.h, self.s, self.graph, "F1", self.edit)
        self.assertIsNone(row)
        self.assertEqual(flags, ["unverified"])

    def test_explicit_opt_in(self):
        h = Harness.__new__(Harness)
        h.cfg = self.h.cfg
        with patch.object(h, "draft", return_value=self.s), patch.object(h, "compose") as compose, \
                patch.object(h, "from_draft", return_value=(self.s, False)), \
                patch.object(h, "finish_initial", return_value=self.s), \
                patch("medharness.reconsider.run") as check, patch.object(graph, "update") as update:
            h.run(self.s.qid, self.s.question)
            self.assertEqual(compose.call_count, 2)
            check.assert_called_once_with(h, self.s)
            update.assert_called_once_with(h, self.s, "D")
        self.assertNotIn("condition_graph", load_config("configs/w15_recheck.toml"))
