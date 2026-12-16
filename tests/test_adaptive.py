import copy
import unittest
from unittest.mock import Mock, patch

from medharness import adaptive
from medharness.pipeline import State
from scripts.paired_studies import checkpoint


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.a = dict(text="Drug A reduced stroke.", spans=["a1"])
        self.s = State("q", "How did stroke risk change?", evidence=["a1", "a2", "b1"])
        self.s.spans = {i: dict(view="abstract", text=t, key=i[0]) for i, t in [
            ("a1", "Stroke frequency decreased."), ("a2", "Methods: participants received drug A."),
            ("b1", "Methods: participants received drug B.")]}
        self.s.answer = [self.a]
        self.h = Mock(cfg=dict(verifier={}, compose=dict(max_sentences=3)))
        self.h.llm.chat.return_value = (dict(answer=["D1"]), {})

    def test_support_can_be_recovered_only_from_same_paper(self):
        reply = Mock(side_effect=[(dict(status="partial", repair=""), None), (dict(status="supported"), None)])
        with patch("medharness.grounding.verify", reply):
            out, attempts = adaptive.screen(Mock(), self.s, self.a)
        self.assertEqual(out["spans"], ["a1", "a2"])
        self.assertEqual([a["action"] for a in attempts], ["original", "context"])
        self.assertNotIn("drug B", str(reply.call_args))

    def test_narrowing_is_checked_again(self):
        self.s.evidence = ["a1"]
        for result in ("supported", "partial"):
            reply = Mock(side_effect=[(dict(status="partial", repair="Stroke frequency decreased."), None),
                                      (dict(status=result), None)])
            with patch("medharness.grounding.verify", reply):
                out, attempts = adaptive.screen(Mock(), self.s, self.a)
            self.assertEqual(bool(out), result == "supported")
            self.assertEqual(attempts[-1]["action"], "narrow")

    def test_unavailable_verifier_retains_draft_verbatim(self):
        previous = [dict(text="Older.", spans=["a1"])]
        self.h.cfg["verifier"] = dict(model="unused", base_url="unused")
        with patch("medharness.grounding.verify", return_value=(dict(status="unavailable"), None)):
            adaptive.reconcile(self.h, self.s, previous)
        self.assertEqual(self.s.answer, previous)
        self.h.llm.chat.assert_not_called()
        self.assertTrue(self.s.events[-1]["verifier_unavailable"])

    def test_ordered_selection_cannot_introduce_text(self):
        candidates = {"A1": self.a, "D1": self.a}
        for ids, expected in [(["A1", "A1", "D1"], ["A1", "D1"]), (["D1", "A3"], []), ([], [])]:
            self.h.llm.chat.return_value = (dict(answer=ids), {})
            self.assertEqual(adaptive.choose(self.h.llm, "Q", candidates, 3)[0], expected)

    def test_empty_rewrite_and_changed_checkpoint_are_rejected(self):
        before = self.s.to_json()
        after = copy.deepcopy(before)
        with self.assertRaisesRegex(ValueError, "Missing second"):
            after["events"] = [dict(stage="select", spans=[])]
            checkpoint("q", before, after, {}, {})
        after["question"] = "different"
        with self.assertRaisesRegex(ValueError, "Different question"):
            checkpoint("q", before, after, {}, {})

    def test_numeric_trial_suffix_can_be_grounded_in_same_paper(self):
        trial = dict(text="Trial STAND-IN 6 found a reduction.", spans=["a1"])
        self.s.spans["a2"]["text"] = "STAND-IN 6, registration NCT00000001."
        self.assertEqual(adaptive._supplement(self.s, trial), ["a2"])
