"""Matched writer views over synthetic, source-local W6 records."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

from medharness import focus, result_memory
from medharness.pipeline import State


class ResultViewTests(unittest.TestCase):
    def setUp(self):
        self.h = SimpleNamespace(cfg={"claim_verification": dict(workers=1, writer_memory=True)}, llm=Mock())
        self.s = State("q", "What changed?", answer=[dict(text="Private draft", spans=[])])

    def add(self, sid, paper, text, *items):
        sp = dict(id=sid, key=paper, text=text, view="abstract")
        self.s.spans[sid] = sp
        self.s.evidence.append(sid)
        rows = result_memory.validate([dict(line=1, **item) for item in items], [sp])
        self.assertEqual(len(rows), len(items))
        self.s.events.append(dict(stage="result_memory", sources=[sid], results=rows, seconds=0))

    def hints(self, mode):
        self.h.cfg["result_view"] = dict(mode=mode)
        return result_memory.hints(self.h, self.s)

    def paired(self):
        """Round-trip graph edges without knowledge of selection or node numbering."""
        before = deepcopy(self.s)
        table, graph = (self.hints(mode) for mode in ("table", "graph"))
        self.assertEqual(self.s, before)
        self.assertLessEqual(max(len(table), len(graph)), 6000)
        self.assertEqual(table.rsplit("\n", 1)[0], graph.rsplit("\n", 1)[0])
        rows = json.loads(table.rsplit("\n", 1)[1])
        data = json.loads(graph.rsplit("\n", 1)[1])
        decoded, targets = {}, {}
        for result, role, target in data["edges"]:
            row = decoded.setdefault(result, {"result": result})
            self.assertNotIn((result, role), targets)
            targets[result, role] = target
            if role == "quoted_from":
                row.update(data["excerpts"][target])
            else:
                row[role] = data["values"][target]
        self.assertEqual(set(targets.values()), set(data["values"]) | set(data["excerpts"]))
        self.assertEqual(list(decoded.values()), rows)
        for row in rows:
            sid = self.s.evidence[int(row["line"][1:]) - 1]
            sp = self.s.spans[sid]
            self.assertEqual((row["paper"], row["span"]), (sp["key"], sid))
            self.assertEqual(row["quote"], sp["text"][row["start"]:row["end"]])
        return rows, targets

    def test_raw_keeps_extraction_and_only_writer_suffix_changes(self):
        quote = "In adults, pain may have decreased."
        self.s.docs["p"] = dict(title="Paper", year=2026)
        self.s.spans["s"] = dict(id="s", key="p", text=quote, view="abstract")
        self.s.evidence = ["s"]
        usage = dict(prompt=10, completion=3, seconds=1, finish="stop")
        item = dict(line=1, quote=quote, outcome="pain")
        self.h.llm.chat.side_effect = [({"results": [item]}, usage)] + [({"sentences": []}, usage)] * 3

        prompts = {}
        for mode in ("raw", "table", "graph"):
            self.h.cfg["result_view"] = dict(mode=mode)
            focus.compose(self.h, self.s, "clinical", dict(max_sentences=4))
            prompts[mode] = self.h.llm.chat.call_args.args[0][-1]["content"]
        self.assertIn("[E1] " + quote, prompts["raw"])
        self.assertEqual(self.hints("raw"), "")
        for mode in ("table", "graph"):
            self.assertTrue(self.hints(mode))
            self.assertEqual(prompts[mode], prompts["raw"] + self.hints(mode))
            self.assertNotIn("Private draft", prompts[mode])
        self.assertEqual([e["stage"] for e in self.s.events], ["result_memory"] + ["focus_write"] * 3)
        self.assertEqual(len(result_memory.prepare(self.h, self.s, ["s"])["s"]), 1)
        self.assertEqual(self.s.cost()["llm_calls"], 4)
        self.assertEqual(self.h.llm.chat.call_count, 4)

    def test_legacy_is_default_and_unknown_modes_fail_before_extraction(self):
        quote = "Pain may have decreased."
        self.add("s", "p", quote, dict(quote=quote, outcome="Pain"))
        default = result_memory.hints(self.h, self.s)
        self.assertEqual(default, self.hints("legacy"))
        self.assertEqual(json.loads(default.splitlines()[-1]), [dict(line="E1", quote=quote, outcome="Pain")])
        self.s.events.clear()
        with self.assertRaisesRegex(ValueError, "result_view.mode"):
            self.hints("garph")
        self.h.cfg["claim_verification"]["writer_memory"] = False
        self.assertEqual(self.hints("table"), "")
        self.h.llm.chat.assert_not_called()

    def test_only_visible_results_with_local_conditions_and_no_cross_paper_identity(self):
        first = "In adults at 2 months, A versus B may reduce pain"
        second = "A did not affect fever"
        other = "B versus A may reduce pain."
        self.add("hidden", "p", "Secret report.", dict(quote="Secret report.", outcome="report"))
        self.add("s", "p", first + " but " + second + ".",
                 dict(quote=first, population="adults", timing="2 months", intervention="A", comparator="B",
                      outcome="pain", effect="may reduce"),
                 dict(quote=second, population="adults", timing="2 months", comparator="B",
                      intervention="A", outcome="fever", effect="did not affect"))
        self.add("t", "p", other, dict(quote=other, intervention="B", comparator="A", outcome="pain"))
        self.add("u", "q", first, dict(quote=first, intervention="A", outcome="pain"))
        self.s.evidence = ["s", "t", "u"]
        rows, targets = self.paired()
        self.assertEqual([r["line"] for r in rows], ["E1", "E1", "E2", "E3"])
        self.assertEqual((rows[0]["population"], rows[0]["timing"]), ("adults", "2 months"))
        self.assertTrue({"population", "timing", "comparator"}.isdisjoint(rows[1]))
        self.assertEqual(rows[1]["effect"], "did not affect")
        self.assertNotEqual(targets["R1", "quoted_from"], targets["R2", "quoted_from"])
        self.assertEqual(targets["R1", "intervention"], targets["R2", "intervention"])
        self.assertNotEqual(targets["R1", "intervention"], targets["R3", "comparator"])
        self.assertNotEqual(targets["R1", "intervention"], targets["R4", "intervention"])
        self.s.evidence = []
        self.assertEqual(self.hints("table"), self.hints("graph"))
        self.assertEqual(self.hints("graph"), "")

    def test_same_excerpt_can_support_separate_results(self):
        quote = "After stimulation, X increased and Y decreased."
        self.add("s", "p", quote, dict(quote=quote, outcome="X", effect="increased"),
                 dict(quote=quote, outcome="Y", effect="decreased"))
        # A prepared record may carry extra explicit context beyond the W6 extraction schema.
        self.s.events[0]["results"][0]["fields"]["condition"] = dict(text="After stimulation", start=0, end=17)
        rows, targets = self.paired()
        self.assertEqual([row["outcome"] for row in rows], ["X", "Y"])
        self.assertEqual(rows[0]["condition"], "After stimulation")
        self.assertNotIn("condition", rows[1])
        self.assertEqual(targets["R1", "quoted_from"], targets["R2", "quoted_from"])
        self.assertNotEqual(targets["R1", "effect"], targets["R2", "effect"])

    def test_both_budgets_keep_identical_complete_results(self):
        for i in range(25):
            quote = "Risk " + ("very " * (104 if i == 0 else 75)) + "slightly decreased at ≥2 years."
            self.add(str(i), "p", quote, dict(quote=quote, outcome="Risk", timing="≥2 years"))
        rows, _ = self.paired()
        self.assertGreater(len(rows), 1)
        self.assertLess(len(rows), 20)
        self.assertEqual(rows[0]["line"], "E2")
        self.assertTrue(all(row["quote"] == quote for row in rows))

    def test_count_limit(self):
        for i in range(21):
            self.add(str(i), "p", "Risk fell.", dict(quote="Risk fell.", outcome="Risk"))
        rows, _ = self.paired()
        self.assertEqual(len(rows), 20)
