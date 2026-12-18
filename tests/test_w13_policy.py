import unittest
from types import SimpleNamespace
from unittest.mock import patch

from medharness import evidence_policy as ep
from medharness.pipeline import State


class PolicyTest(unittest.TestCase):
    def setUp(self):
        self.h = SimpleNamespace(cfg={"focus": {"max_sentences": 4}}, llm=None)
        self.s = s = State("id", "Compare the results.")
        s.docs = {k: dict(key=k, pmid=k, title=k, abstract="A finding.", year=2021) for k in "123"}
        s.spans = {k: dict(key=k, text=k) for k in s.docs}
        self.a, self.b, self.c = [dict(text=k, spans=[k]) for k in s.docs]
        s.answer = [self.a, self.b]
        s.events = [dict(stage="scope_pool", seconds=0, eligible=["C3"], candidates={"C3": self.c})]

    def test_audit_only_removes_synthesis(self):
        rel = dict(text="Contrast", spans=["1", "2"])
        self.s.answer.append(rel)
        self.s.events.append(dict(stage="scope_merge", relation=rel, answer=list(self.s.answer)))
        with patch.object(ep.pair_grounding, "check", return_value={"supported": False}):
            state = next(ep.checkpoints(self.h, self.s, 0))[1]
        self.assertEqual(state.answer, [self.a, self.b])
        self.assertEqual(state.events[1]["answer"][-1], rel)

    def test_stop_cost_is_carried(self):
        with patch.object(ep.study_binding, "ask", return_value=(
                dict(operation="STOP", reason="Complete"), dict(prompt=19, completion=7, seconds=1), None)) as ask:
            costs = [s.cost()["llm_calls"] for _, s in ep.checkpoints(self.h, self.s, 4)]
        self.assertEqual(costs, [0, 1, 1, 1, 1])
        ask.assert_called_once()

    def test_no_repeats_or_same_registry(self):
        menu = lambda: ep.operations(self.s, ep.inventory(self.s))
        self.assertIn("ADD C3", menu())
        self.assertIn("COMPARE S1 S2", menu())
        self.assertIn("REREAD P3", menu())
        for target in ["C3", "P3"]:
            self.s.events.append(dict(stage="policy_decision", target=target))
        for d in self.s.docs.values():
            d["abstract"] = "Trial NCT12345678."
        self.assertNotIn("COMPARE S1 S2", menu())
        self.assertNotIn("ADD C3", menu())
        self.assertNotIn("REREAD P3", menu())

    def test_only_verified_append(self):
        before = self.s.answer
        with patch.object(ep.scope, "_call", return_value={"accept": False}):
            self.assertFalse(ep.admit(self.h, self.s, self.c, {})[0])
        self.assertEqual(self.s.answer, before)
        with patch.object(ep.scope, "_call", return_value={"accept": True}):
            self.assertTrue(ep.admit(self.h, self.s, self.c, {})[0])
            self.assertFalse(ep.admit(self.h, self.s, self.c, {})[0])
        self.assertEqual(self.s.answer, [*before, self.c])
        self.assertIn("3", self.s.evidence)

    def test_invalid_operation_or_cap(self):
        for cap in (-1, True, 5):
            with self.assertRaises(ValueError):
                list(ep.checkpoints(self.h, self.s, cap))
        with patch.object(ep.study_binding, "ask", return_value=(
                dict(operation="REREAD P99"), None, None)):
            self.assertFalse(ep.step(self.h, self.s, 1))
        self.assertEqual(self.s.events[-1]["action"], "STOP")


class AbstentionTest(unittest.TestCase):
    def test_empty_never_wins_or_vanishes(self):
        import random
        from scripts.w7_blind import memberships, packet

        gold = dict(qid="1", question="q", nuggets=[dict(text="Reported 20 patients.")])
        empty = dict(qid="1", question="q", answer=[])
        filled = dict(empty, answer=[dict(text="Reported 20 patients.", spans=["p"])],
                      spans={"p": dict(text="20 patients")})
        with self.assertRaises(ValueError):
            packet(gold, dict(empty=empty), random.Random(7))
        doc, key = packet(gold, dict(empty=empty, filled=filled), random.Random(7), allow_empty=True)
        mappings = memberships(doc, [dict(groups=[[1]], why="Direct evidence")])
        by_arm = {arms[0]: mappings[k] for k, arms in key.items()}
        self.assertEqual(by_arm, dict(empty=[False], filled=[True]))
        with self.assertRaises(ValueError):
            packet(gold, dict(empty=dict(empty, question="other")), random.Random(7), allow_empty=True)
