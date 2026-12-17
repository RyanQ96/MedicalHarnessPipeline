"""Frozen input boundaries and the matching opt-in live path, without model calls."""
from copy import deepcopy
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import focus
from medharness.cli import load_config
from medharness.pipeline import Harness, State
from scripts.w7_replay import checkpoint, extraction, order_for


class FrozenInputTests(TestCase):
    def setUp(self):
        self.trace = dict(qid="Q", question="Does therapy work?", plan=dict(facets=["pain"]), rounds=[],
                          docs={"p": dict(passages={})}, answer=[dict(text="final")], evidence=["late"],
                          spans={k: dict(key="p", text=k, view="abstract") for k in ("early", "writer", "late")},
                          events=[
                              dict(stage="select", spans=["early"]),
                              dict(stage="compose", answer=[dict(text="draft", spans=["early"])]),
                              dict(stage="focus_papers", keys=["p"], pool=["p"]),
                              dict(stage="focus_core", keys=["p"], ranked=[]),
                              dict(stage="select", pool=["p"], spans=["writer"]),
                              dict(stage="result_memory", key="p", sources=["writer"],
                                   results=[dict(key="p", span="writer")]),
                              dict(stage="focus_write", answer=[dict(text="proposal")]),
                              dict(stage="result_memory", key="p", sources=["late"], results=[]),
                              dict(stage="claim_decision", result="final"),
                          ])

    def test_only_draft_and_prefix_survive_replay(self):
        original = deepcopy(self.trace)
        s, short, core, prior = checkpoint(self.trace)
        self.assertEqual(s.events, self.trace["events"][:4])
        self.assertEqual(s.answer, self.trace["events"][1]["answer"])
        self.assertEqual(list(s.spans), ["early"])
        self.assertFalse(s.evidence)
        self.assertEqual(order_for(s, short, core, "A", {}), ["p"])
        s.docs["p"]["passages"]["extra"] = {}
        s.answer[0]["text"] = "changed"
        short["pool"].append("extra")
        prior["spans"].clear()
        self.assertEqual(original, self.trace)

    def test_refuse_unexpected_selection_history(self):
        self.trace["events"][4]["pool"] = ["other"]
        with self.assertRaises(ValueError):
            checkpoint(self.trace)

    def test_reuse_only_pre_writer_extractions_from_the_same_window(self):
        s, _, _, prior = checkpoint(self.trace)
        s.spans["writer"] = self.trace["spans"]["writer"].copy()
        cached = extraction(self.trace, s, prior["spans"])
        self.assertEqual(cached, [self.trace["events"][5]])
        cached[0]["results"].clear()
        self.assertTrue(self.trace["events"][5]["results"])
        for change in (dict(error="truncated"), dict(sources=["late"]),
                       dict(results=[dict(key="p", span="late")]), dict(key="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                broken = deepcopy(self.trace)
                broken["events"][5].update(change)
                extraction(broken, s, prior["spans"])
        s.spans["writer"]["text"] = "different"
        with self.assertRaises(ValueError):
            extraction(self.trace, s, prior["spans"])


class LiveFocusTests(TestCase):
    def run_focus(self, policy=None, empty=False):
        h = Harness.__new__(Harness)
        config = "w7_revision.toml" if policy else "w6_claims.toml"
        h.cfg = load_config(Path(__file__).resolve().parents[1] / "configs" / config)
        if policy:
            h.cfg["allocation"]["policy"] = policy
        h.llm = Mock()
        h.pmc = None
        h.verify = Mock()
        s = State("Q", "Does therapy work?", plan=dict(facets=["pain"]))
        pool = [] if empty else list("12345678")
        if not empty:
            # A registry report falls outside the preview cap.
            s.events = [dict(stage="retrieve", tag="SEARCH_REGISTRY", top=[("9", 1)])]
            for k in [*pool, "9"]:
                s.docs[k] = h._doc(dict(pmid=k, title="Trial report", abstract="Therapy reduced pain."))
        answer = [dict(text="Therapy reduced pain.", spans=["9#a0"])]
        with (patch.object(focus, "route", return_value=("clinical", [])),
              patch.object(focus, "search", return_value=(pool, [])),
              patch.object(focus, "_ask", return_value=(dict(papers=[1, 2, 3, 4]), {}, None)),
              patch.object(focus, "compose", return_value=[] if empty else answer),
              patch("medharness.adaptive.reconcile") as reconcile,
              patch("medharness.coverage_revision.revise") as revise):
            def after_verification(*args, **kwargs):
                h.verify.assert_called_once_with(s)
                revise.assert_not_called()

            reconcile.side_effect = after_verification
            focus.update(h, s)
            if policy and not empty:
                revise.assert_called_once_with(h, s, [*pool, "9"],
                                               dict(evidence_first=True, max_sentences=10,
                                                    extra_sentences=0, max_new=3))
                reconcile.assert_called_once()
            else:
                revise.assert_not_called()
        return next(e["pool"] for e in s.events if e["stage"] == "select")

    def test_live_budget_and_registry_anchor(self):
        self.assertEqual(self.run_focus(), ["9", "1"])
        self.assertEqual(self.run_focus("A"), ["9", "1"])
        self.assertEqual(self.run_focus("B"), ["9", "1", "2", "3"])
        self.assertEqual(self.run_focus("C"), list("91234567"))
        self.assertEqual(self.run_focus("D"), ["9", "1", "2", "3"])

    def test_empty_focus_keeps_original_fallback(self):
        self.assertEqual(self.run_focus("D", empty=True), [])
