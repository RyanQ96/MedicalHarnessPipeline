"""Synthetic, no client or model: exercise the real preserve → appeal → merge boundary."""
import copy
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from medharness import reconsider, scope_synthesis as synth
from medharness.pipeline import State


def objections(*ids):
    return {"violations": [{"id": cid, "reason": "wrong analysis"} for cid in ids]}


class FillGuardTests(unittest.TestCase):
    def setUp(self):
        self.s = State("fixture", "Compare the two studies.")
        self.h = SimpleNamespace(llm=object(), cfg={
            "scope_synthesis": {"guard_challenged_fills": True}, "focus": {"max_sentences": 6},
            "verifier": {}, "reconsider": {"mode": "check", "confirm": True},
        })
        self.pool = {}
        for name in ("first", "second", "third"):
            self.s.docs[name] = dict(key=name, title=name, year=2000)
            self.s.spans[name] = dict(key=name, text="Original " + name, view="abstract")
            self.pool[name] = dict(text="Finding " + name, spans=[name])
        self.facets = [dict(part=k, ids=[k]) for k in self.pool]

    def finish(self, picked, revision, appeal=None):
        calls = {}
        replies = {"scope_pick": {"ids": picked}, "scope_revision": revision, "scope_appeal": appeal}

        def respond(s, llm, stage, system, data, schema, limit):
            self.assertNotIn(stage, calls)
            self.assertIsNotNone(replies[stage])
            calls[stage] = data
            s.log(stage, 0, response=replies[stage], error=None)
            return replies[stage]

        self.s.log("scope_pool", 0, candidates=self.pool, eligible=list(self.pool), facets=self.facets)
        with patch.object(synth, "_call", side_effect=respond), patch.object(synth, "LLM"), \
                patch.object(synth, "compare", return_value=None) as compare:
            synth.finish(self.h, self.s, (self.pool, {}, self.facets), "G")
        merge = self.s.events[-1]
        self.assertEqual(merge["stage"], "scope_merge")
        if compare.called:
            self.assertEqual(list(compare.call_args.args[2]), merge["selected"])
        self.assertEqual(merge["answer"], self.s.answer)
        return merge, calls

    def test_direct_pick_survives_clearance_but_challenged_fill_does_not(self):
        merge, calls = self.finish(["first", "first", "unknown"], objections("first", "second"), objections())
        self.assertEqual(list(calls["scope_revision"]["proposals"]), ["first", "second", "third"])
        self.assertEqual(list(calls["scope_appeal"]["proposals"]), ["first", "second"])
        self.assertEqual(merge["selected"], ["first", "third"])
        self.assertEqual(merge["withheld_fills"], ["second"])
        self.assertEqual(self.s.evidence, ["first", "third"])

    def test_default_false_and_truthy_non_boolean_match_legacy_trace(self):
        before = copy.deepcopy(self.s)
        for opt in (None, False, "true", 1):
            with self.subTest(opt=opt):
                self.s = copy.deepcopy(before)
                self.h.cfg["scope_synthesis"] = {} if opt is None else {"guard_challenged_fills": opt}
                merge, _ = self.finish(["first"], objections("second"), objections())
                self.assertEqual(merge["selected"], list(self.pool))
                self.assertNotIn("withheld_fills", merge)

    def test_revision_requires_in_scope_id_and_nonblank_reason(self):
        revision = objections("bogus", "second")
        revision["violations"][1]["reason"] = " \n"
        merge, calls = self.finish([], revision)
        self.assertEqual(merge["selected"], list(self.pool))
        self.assertNotIn("scope_appeal", calls)

    def test_appeal_error_is_not_a_nomination_or_a_new_veto(self):
        # _call returns {} on transport/schema error. Direct picks keep the legacy rule.
        merge, _ = self.finish(["first"], objections("first", "second"), {})
        self.assertEqual(merge["selected"], ["first", "third"])

    def test_repeated_flags_and_partial_double_veto(self):
        merge, _ = self.finish(["first"], objections("first", "second", "second"),
                               objections("first", "third"))
        self.assertEqual(merge["selected"], ["third"])
        self.assertEqual(merge["withheld_fills"], ["second"])

    def test_repaired_sibling_survives_same_report_and_result_line(self):
        self.pool["third"] = dict(text="Corrected finding", spans=["second"])
        merge, _ = self.finish(["third"], objections("second"), objections())
        self.assertEqual(merge["selected"], ["third", "first"])
        self.assertEqual(self.s.answer[0], self.pool["third"])

    def test_all_removed_fallback_does_not_restore_held_fills(self):
        other = dict(text="Separate previous statement", spans=["second"])
        self.s.answer = list(self.pool.values()) + [other]
        merge, _ = self.finish(["first"], objections(*self.pool), objections("first", "third"))
        self.assertTrue(merge["fallback"])
        self.assertEqual(merge["selected"], [])
        self.assertEqual(merge["withheld_fills"], ["second"])
        self.assertEqual(self.s.answer, [other])

    def test_empty_picker_all_challenged_can_leave_empty_answer(self):
        self.s.answer = list(self.pool.values())
        merge, _ = self.finish([], objections(*self.pool), objections())
        self.assertTrue(merge["fallback"])
        self.assertEqual(self.s.answer, [])

    def test_empty_pool_preserves_existing_fallback_without_any_review(self):
        self.s.answer = [self.pool["second"]]
        self.pool, self.facets = {}, []
        merge, calls = self.finish([], {})
        self.assertTrue(merge["fallback"])
        self.assertEqual(calls, {})
        self.assertEqual(merge["selected"], [])
        self.assertEqual(len(self.s.answer), 1)

    def test_no_refill_or_reordering_after_truncation(self):
        self.h.cfg["focus"]["max_sentences"] = 2
        merge, _ = self.finish(["first", "third"], objections("second"), objections())
        self.assertEqual(merge["selected"], ["first"])

    def test_later_check_cannot_auto_rescue_a_cleared_fill(self):
        self.finish(["first"], objections("second"), objections())
        obs = reconsider.menu(self.h, self.s)
        self.assertNotIn(reconsider.CHECK, obs["available"])
        self.assertEqual(list(obs["available"][reconsider.WRITE]), ["second"])
        self.assertEqual(reconsider.choose(self.h, self.s, obs, "check"), reconsider.STOP)
        with patch.object(synth, "_call", return_value={"ids": []}) as choose:
            reconsider.execute(self.h, self.s, obs, reconsider.WRITE)
        self.assertEqual(choose.call_args.args[2], "reconsider_pick")
        self.assertNotIn(self.pool["second"], self.s.answer)

    def test_rewrite_requires_fresh_nomination_and_verification(self):
        self.finish(["first"], objections("second"), objections())
        self.h.cfg["reconsider"]["mode"] = "rule"
        replacement = dict(text="A corrected, independently checked statement.", spans=["second"])
        with patch.object(synth, "_call", side_effect=[{"ids": ["second"]},
                                                     {"text": replacement["text"]}]) as call, \
                patch.object(reconsider, "verify", return_value={"accept": True}) as verify, \
                patch.object(reconsider, "confirm", return_value=True) as confirm:
            reconsider.run(self.h, self.s)
        self.assertEqual([c.args[2] for c in call.call_args_list], ["reconsider_pick", "reconsider_write"])
        verify.assert_called_once_with(self.h, self.s, replacement)
        confirm.assert_called_once_with(self.h, self.s, replacement)
        self.assertEqual(self.s.answer[-1], replacement)
        self.assertNotIn(self.pool["second"], self.s.answer)

    def test_double_veto_keeps_independent_recheck_and_confirmation(self):
        merge, _ = self.finish(["first"], objections("second"), objections("second"))
        self.assertEqual(merge["withheld_fills"], [])  # Already blocked without the guard.
        before = list(self.s.answer)
        with patch.object(reconsider, "verify", return_value={"accept": True}) as verify, \
                patch.object(reconsider, "confirm", return_value=False) as confirm:
            reconsider.run(self.h, self.s)
        verify.assert_called_once_with(self.h, self.s, self.pool["second"])
        confirm.assert_called_once()
        self.assertEqual(self.s.answer, before)
        self.assertNotIn("second", self.s.evidence)
