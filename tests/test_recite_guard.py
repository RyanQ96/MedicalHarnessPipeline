"""Readback disagreements: synthetic inputs only; no service, corpus or model."""
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import adaptive, claims
from medharness.pipeline import State


def locate(status="contradicted", gap="cross-report scope", anchor=1, shorter=""):
    return dict(status=status, anchor=anchor, context=[], missing=gap, narrower=shorter), {}


def check(status="supported"):
    return dict(status=status, issue="", repair=""), {}


class ReciteTests(TestCase):
    def read(self, locations, verdicts, *, flag=True, text="The reports agree on a lower rate.",
             keys=None, lines=None, direct_only=False):
        keys = keys or list("abc"[:len(locations)])
        lines = lines or ["The report found a lower rate."] * len(keys)
        spans = [dict(id=f"{k}#{i}", key=k, text=v, view="abstract")
                 for i, (k, v) in enumerate(zip(keys, lines, strict=True))]
        articles = None if direct_only else [dict(key=k, spans=[]) for k in dict.fromkeys(keys)]
        sentence = dict(text=text, spans=[s["id"] for s in spans])
        cfg = {} if flag is None else {"claim_verification": {"guard_disputed_recite": flag}}
        h = SimpleNamespace(llm=Mock(), cfg=cfg)
        h.llm.chat.side_effect = locations
        verifier = Mock()
        verifier.chat.side_effect = verdicts
        result, events = claims._check_one(h, verifier, {}, sentence, spans, articles)
        self.assertEqual(h.llm.chat.call_count, len(locations))
        self.assertEqual(verifier.chat.call_count, len(verdicts))
        return result, events

    def test_two_disputed_successes_one_insufficient(self):
        locs = [locate(), locate(), locate()]
        oks = [check(), check(), check("insufficient")]
        legacy, old = self.read(locs, oks, flag=None)
        self.assertEqual(legacy["spans"], ["a#0"])
        result, events = self.read(locs, oks)
        self.assertIsNone(result)
        self.assertEqual([i for i, e in enumerate(events) if e.pop("recite_withheld", False)], [1, 3])
        self.assertEqual(events, old)  # No swapped citations or altered model verdicts.

    def test_non_boolean_does_not_enable(self):
        for flag in (False, 1, "true"):
            kept, events = self.read([locate(), locate()], [check(), check()], flag=flag)
            self.assertEqual(kept["spans"], ["a#0"])
            self.assertFalse(any("recite_withheld" in e for e in events))

    def test_one_unopposed_success_is_not_all_disputed(self):
        # A filter on ANY dispute would fail this case. Order is not the decision rule.
        for locs in ([locate("supported"), locate()], [locate(), locate("supported")]):
            yes = [check(), check()]
            self.assertEqual(self.read(locs, yes), self.read(locs, yes, flag=False))
            self.assertIsNotNone(self.read(locs, yes)[0])

    def test_unanchored_and_insufficient_attempts_do_not_vote(self):
        result, events = self.read([locate(anchor=0), locate(), locate("missing")],
                                   [check(), check("insufficient")])
        self.assertIsNone(result)
        self.assertEqual([e["candidate"]["spans"] for e in events if e.get("recite_withheld")], [["b#1"]])
        result, _ = self.read([locate(anchor=0), locate("missing")], [check()])
        self.assertEqual(result["spans"], ["b#1"])

    def test_missing_blank_or_unstructured_reason_is_not_contradiction(self):
        for item in (locate("missing"), locate(gap="  "), locate(gap=None), locate(gap=[])):
            result, _ = self.read([item, locate()], [check(), check("partial")])
            self.assertEqual(result["spans"], ["a#0"])

    def test_single_pooled_report_and_duplicate_spans_do_not_trigger(self):
        for docs in (["a"], ["a", "a"]):
            result, events = self.read([locate()], [check()], keys=docs,
                                       text="The pooled analysis found no evidence of a difference.")
            self.assertIsNotNone(result)
            self.assertFalse(any(e.get("recite_withheld") for e in events))

    def test_redundant_citations_can_reduce_to_a_pooled_witness(self):
        text = "The pooled analysis of the two cohorts found no evidence of a difference."
        result, _ = self.read([locate(), locate("supported", "")], [check("insufficient"), check()],
                              text=text, lines=["Only one cohort was studied.", text])
        self.assertEqual(result, dict(text=text, spans=["b#1"]))

    def test_independent_local_result_kept_on_missing(self):
        result, _ = self.read([locate("missing"), locate("missing")], [check(), check()],
                              text="The treated group had a lower rate.")
        self.assertIsNotNone(result)

    def test_existing_blockers_not_counted_as_disputes(self):
        for fail in ("unavailable", "contradicted"):
            result, events = self.read([locate(), locate()], [check(), check(fail)])
            self.assertIsNone(result)
            self.assertFalse(any(e.get("recite_withheld") for e in events))
        result, events = self.read([locate(), RuntimeError("offline")], [check()])
        self.assertIsNone(result)
        self.assertTrue(events[-1]["error"])
        self.assertFalse(any(e.get("recite_withheld") for e in events))

    def test_existing_narrow_path_needs_both_checks(self):
        shorter = "The first report found a lower rate."
        for valid, final in ((False, None), (True, "partial"), (True, "supported")):
            replies = [check("partial"), (dict(valid=valid), {})]
            if valid:
                replies.append(check(final))
            result, events = self.read([locate(shorter=shorter), locate(anchor=0)], replies)
            self.assertEqual(bool(result), final == "supported")
            self.assertFalse(any(e.get("recite_withheld") for e in events))
            if result:
                self.assertEqual(result, dict(text=shorter, spans=["a#0"]))

    def test_joint_verification_is_never_replaced_by_unchecked_union(self):
        text = "The first report found fewer events whereas the second report found more events."
        for direct in (False, True):
            for verdict in ("supported", "contradicted"):
                result, events = self.read([locate("supported"), locate("supported", anchor=2)],
                                           [check(), check(), check(verdict)], text=text, direct_only=direct)
                self.assertEqual(events[-1]["action"], "joint")
                self.assertEqual(bool(result), verdict == "supported")

    def test_reconciliation_cannot_restore_withheld_draft_or_reuse_its_ids(self):
        cfg = dict(verifier={}, claim_verification=dict(workers=1, guard_disputed_recite=True))
        target = dict(text="Both cohorts had lower rates.", spans=["a", "b"])
        local = dict(text="The first cohort had lower rates.", spans=["a"])
        articles = [dict(key=k, spans=[]) for k in "ab"]
        for survivors in ([], [local]):
            s = State("example", "Which cohorts improved?", answer=[target] + survivors)
            s.spans = {k: dict(key=k, id=k, view="abstract", text="Rates were lower.") for k in "ab"}
            h = SimpleNamespace(cfg=cfg, llm=Mock())
            h.llm.chat.side_effect = [locate(), locate()]
            verifier = Mock()
            verifier.chat.return_value = check()
            with (patch("medharness.llm.LLM", return_value=verifier),
                  patch.object(claims.result_memory, "prepare", return_value={}),
                  patch.object(claims.readback, "search", return_value=dict(articles=articles)),
                  patch.object(adaptive, "choose", return_value=([], None)) as choose):
                adaptive.reconcile(h, s, [target], preserve_order=True, limit=3)
            self.assertEqual(s.answer, survivors)
            self.assertEqual(choose.call_args.args[2], {"A2": local} if survivors else {})
            self.assertEqual(s.events[-1]["decisions"]["D1"], "insufficient")
            self.assertFalse(s.events[-1]["kept_previous"])
            self.assertEqual(h.llm.chat.call_count, 2)

    def test_no_unverified_narrowing_or_original_fallback(self):
        # Even a plausible suggested narrower cannot be shipped without a separate check.
        proposed = "The first report found a lower rate."
        result, events = self.read([locate(shorter=proposed), locate(anchor=0)], [check()])
        self.assertIsNone(result)
        self.assertEqual([e["stage"] for e in events], ["locate_result", "check_sentence", "locate_result"])
