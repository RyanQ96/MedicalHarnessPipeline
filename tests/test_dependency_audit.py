"""Synthetic reports and a stubbed verifier, including the real call and trace path."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import dependency_audit as audit
from medharness.pipeline import State


def verdict(status="supported"):
    return dict(status=status, reason="Checked the stated endpoint.")


def joint(first="supported", comparison="supported"):
    return dict(R1=first, R2="supported", comparison=comparison, reason="Checked both reports.")


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.h = SimpleNamespace(cfg=dict(verifier=dict(base_url="http://unused", model="verifier")))
        self.one = dict(text="A reported an increase.", spans=["a", "a2"])
        self.cross = dict(text="Both A and B reported a decrease.", spans=["a", "b", "a2"])
        self.s = State("x", "HIDDEN_QUESTION", docs={
            "p": dict(title="Report A", year=2010, abstract="HIDDEN_ABSTRACT"),
            "q": dict(title="Report B", year=2020, abstract="HIDDEN_ABSTRACT")},
            spans={"a": dict(key="p", text="A increased."), "a2": dict(key="p", text="A details."),
                   "b": dict(key="q", text="B decreased.")},
            answer=[self.one, self.cross], evidence=["a", "a2", "b"],
            events=[dict(stage="prior", gold="HIDDEN_GOLD", seconds=0)])
        self.parts = dict(R1="A reported a decrease.", R2="B reported a decrease.")

    def check(self, *responses):
        calls = []

        def chat(client, messages, spec, max_tokens):
            self.assertEqual(client.model, "verifier")
            self.assertNotIn("HIDDEN", str(messages))
            self.assertLessEqual(sum(len(m["content"].encode()) for m in messages) + max_tokens, 8192)
            output = responses[len(calls)]
            calls.append(json.loads(messages[-1]["content"]))
            if isinstance(output, Exception):
                raise output
            return output, dict(prompt=20, completion=10, seconds=1, finish="stop")

        with patch.object(audit.LLM, "chat", chat):
            audit.audit(self.h, self.s)
        self.assertEqual(len(calls), len(responses))
        decisions = [e for e in self.s.events if e["stage"] == "dependency_decision"]
        self.assertTrue(all(e["stage"].startswith("dependency_") for e in self.s.events[1:]))
        return calls, decisions

    def test_blinded_local_evidence_and_confirmed_removal(self):
        original = self.s.answer
        calls, decisions = self.check(self.parts, verdict("result"), verdict(), joint("result"))
        self.assertEqual(calls[0]["sentence"], self.cross["text"])
        self.assertEqual(calls[1], dict(label="R1", statement=self.parts["R1"],
            report=dict(title="Report A", report_year=2010, excerpts=["A increased.", "A details."])))
        self.assertEqual(calls[2], dict(label="R2", statement=self.parts["R2"],
            report=dict(title="Report B", report_year=2020, excerpts=["B decreased."])))
        self.assertEqual(calls[3], dict(sentence=self.cross["text"],
            reports={"R1": calls[1]["report"], "R2": calls[2]["report"]}))
        self.assertEqual(self.s.cost()["llm_calls"], 4)
        self.assertEqual([(d["index"], d["removed"]) for d in decisions], [(2, True)])
        self.assertEqual(self.s.answer, [self.one])
        self.assertIs(self.s.answer[0], self.one)
        self.assertEqual(original, [self.one, self.cross])
        self.assertEqual(self.s.evidence, ["a", "a2", "b"])

    def test_comparison_only_requires_independent_confirmation(self):
        for status in ("causality", "scope", "significance"):
            with self.subTest(status=status):
                self.setUp()
                calls, decisions = self.check(self.parts, verdict(), verdict(),
                                              joint(comparison=status), verdict(status))
                self.assertEqual(calls[-1], calls[-2])
                self.assertEqual(decisions[0]["reason"], "confirmed_comparison")
                self.assertEqual(self.s.answer, [self.one])

    def test_retain_on_disagreement_uncertainty_or_failure(self):
        for responses in [
            [self.parts, verdict(), verdict(), joint()],
            [self.parts, verdict("result"), verdict(), joint("scope")],
            [self.parts, verdict("result"), verdict("unclear"), joint("result")],
            [self.parts, verdict("result"), {}, joint("result")],
            [self.parts, verdict("result"), verdict(), dict(joint("result"), reason="")],
            [self.parts, verdict("result"), verdict(), TimeoutError("timeout")],
            [self.parts, verdict(), verdict(), joint(comparison="scope"), verdict("causality")],
            [self.parts, verdict(), verdict(), joint(comparison="scope"), None],
            [dict(R1="Ambiguous.")], [dict(R1="A", R2="")], [RuntimeError("offline")],
        ]:
            with self.subTest(responses=responses):
                self.setUp()
                _, decisions = self.check(*responses)
                self.assertFalse(decisions[0]["removed"])
                self.assertEqual(self.s.answer, [self.one, self.cross])

    def test_no_empty_answer_and_original_indices(self):
        self.s.answer = [self.cross, self.cross.copy()]
        _, decisions = self.check(*[self.parts, verdict("result"), verdict(), joint("result")] * 2)
        self.assertEqual(len(self.s.answer), 2)
        self.assertEqual([(d["index"], d["removed"]) for d in decisions], [(1, False), (2, False)])

    def test_skip_oversized_instead_of_truncating(self):
        self.s.spans["b"]["text"] = "é" * 5000
        _, decisions = self.check()
        self.assertEqual(decisions[0]["reason"], "context_limit")
        self.assertFalse(decisions[0]["removed"])

    def test_single_report_no_model_or_decisions(self):
        self.s.answer = [self.one]
        self.h.cfg = {}
        self.assertEqual(self.check(), ([], []))
        self.assertIs(self.s.answer[0], self.one)
