"""Synthetic controls for paired citation checks. No model or corpus access."""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from medharness import pair_grounding as pair
from medharness.pipeline import State


def reply(out, finish="stop"):
    return out, dict(prompt=10, completion=5, seconds=1, finish=finish)


def payload(call):
    return json.loads(call.args[0][1]["content"])


class PairTests(unittest.TestCase):
    def setUp(self):
        self.s = State("blind-id", "SECRET question")
        self.s.docs = {k: dict(pmid=k, title="SECRET title", abstract="SECRET abstract") for k in "xyz"}
        self.a = "RAIN reported lower mortality with drug X in adults."
        self.b = "SNOW reported higher mortality with drug X in adults."
        self.s.spans = {sid: dict(key=k, text=t) for sid, k, t in [
            ("a", "x", self.a), ("b", "y", self.b), ("c", "x", "RAIN compared X with placebo."),
            ("d", "z", "Third paper."), ("e", "x", "SECRET uncited line.")]}
        self.row = dict(text=self.a[:-1] + ", whereas " + self.b, spans=["a", "b", "c", "a"])
        self.left = dict(text=self.a, spans=["a", "c", "a"])
        self.right = dict(text=self.b, spans=["b"])
        self.h = SimpleNamespace(llm=Mock(), cfg={"verifier": dict(model="test-verifier")})
        self.h.llm.chat.return_value = reply(dict(left=self.a, right=self.b))
        self.verifier = Mock()
        factory = patch.object(pair, "LLM", return_value=self.verifier)
        self.factory = factory.start()
        self.addCleanup(factory.stop)
        self.yes = reply(dict(supported=True, reason="Attributed correctly"))
        self.audit = dict(faithful=True, compatible=True, kind="mixed", basis="opposite", reason="Opposed")

    def verify(self, **changes):
        self.verifier.chat.side_effect = [self.yes, self.yes]
        self.h.llm.chat.side_effect = [self.h.llm.chat.return_value, reply(dict(self.audit, **changes))]
        return pair.check(self.h, self.s, self.row)

    def test_isolated_sides_and_blind_relation(self):
        result = self.verify()
        self.assertTrue(result["supported"])
        self.assertEqual(result["kind"], "mixed")
        self.assertEqual([side["key"] for side in result["sides"]], ["x", "y"])
        self.factory.assert_called_once_with(model="test-verifier")
        split, audit = map(payload, self.h.llm.chat.call_args_list)
        a, b = map(payload, self.verifier.chat.call_args_list)
        self.assertEqual(a, dict(claim=self.a, excerpts=[self.a, self.s.spans["c"]["text"]]))
        self.assertEqual(b, dict(claim=self.b, excerpts=[self.b]))
        self.assertEqual(split, dict(sentence=self.row["text"], left=a["excerpts"], right=b["excerpts"]))
        self.assertEqual(audit, dict(sentence=self.row["text"], left=a, right=b))
        self.assertEqual([e["stage"] for e in self.s.events],
                         ["pair_split", "pair_side", "pair_side", "pair_relation"])
        self.assertEqual(self.s.cost()["llm_calls"], 4)

    def test_swapped_sources_cannot_borrow_support(self):
        self.h.llm.chat.return_value = reply(dict(left=self.b, right=self.a))
        self.verifier.chat.side_effect = [reply(dict(supported=False, reason="Swapped")), self.yes]
        result = pair.check(self.h, self.s, self.row)
        self.assertFalse(result["supported"])
        self.assertEqual([side["supported"] for side in result["sides"]], [False, True])
        left, right = map(payload, self.verifier.chat.call_args_list)
        self.assertEqual(left["claim"], self.b)
        self.assertNotIn(self.b, left["excerpts"])
        self.assertEqual(right, dict(claim=self.a, excerpts=[self.b]))

    def test_true_claims_cannot_rescue_repaired_or_unsupported_relation(self):
        self.row["text"] = self.row["text"].replace("lower", "higher")
        self.assertFalse(self.verify(faithful=False)["supported"])
        self.assertFalse(self.verify(compatible=False)["supported"])
        for basis in ("scope", "agree", "significance_only", "unclear"):
            self.assertFalse(self.verify(basis=basis)["supported"], basis)

    def test_explicit_limits_or_concordance_can_pass_in_existing_sentence(self):
        for kind in ("scope", "agree"):
            result = self.verify(kind=kind, basis=kind)
            self.assertTrue(result["supported"])
            self.assertEqual(result["kind"], kind)

    def test_reject_dangling_extra_title_only_or_oversized_citations_before_call(self):
        self.s.spans["title"] = dict(key="y", text="A title", view="title")
        self.s.spans["huge"] = dict(key="y", text="x" * 12000)
        for ids in ([], ["a", "c"], ["a", "b", "d"], ["a", "b", "lost"], ["a", "title"], ["a", "huge"]):
            self.assertFalse(pair.check(self.h, self.s, dict(self.row, spans=ids))["supported"])
        self.h.llm.chat.assert_not_called()

    def test_transport_failure_logged_and_propagated(self):
        self.verifier.chat.side_effect = RuntimeError("offline")
        with self.assertRaisesRegex(RuntimeError, "offline"):
            pair.check(self.h, self.s, self.row)
        self.assertEqual(self.s.events[-1]["error"], "offline")
        self.assertIsNone(self.s.events[-1]["usage"])

    def test_incomplete_split_fails_closed(self):
        self.h.llm.chat.return_value = reply(dict(left=self.a, right=self.b), finish="length")
        self.assertFalse(pair.check(self.h, self.s, self.row)["supported"])
        self.assertEqual(self.s.events[-1]["error"], "incomplete")
        self.verifier.chat.assert_not_called()

    def test_propose_mixed_only_and_preserve_citations(self):
        for basis in ("scope", "significance_only", "agree", "unclear", "opposite", "benefit_vs_null", "competing"):
            self.h.llm.chat.return_value = reply(dict(text=self.row["text"], basis=basis))
            row = pair.compare(self.h, self.s, self.left, self.right)
            if basis in ("opposite", "benefit_vs_null", "competing"):
                self.assertEqual(row, dict(self.row, spans=["a", "c", "b"]))
            else:
                self.assertIsNone(row)
        self.assertEqual(self.s.events[-1]["stage"], "pair_compare")
        self.assertNotIn("SECRET", str(payload(self.h.llm.chat.call_args)))
        self.verifier.chat.assert_not_called()

    def test_only_independent_single_report_inputs(self):
        for other in (self.left, self.row):
            self.assertIsNone(pair.compare(self.h, self.s, self.left, other))
        for d in self.s.docs.values():
            d["abstract"] = "Clinical trial NCT12345678"
        self.assertIsNone(pair.compare(self.h, self.s, self.left, self.right))
        self.h.llm.chat.assert_not_called()
