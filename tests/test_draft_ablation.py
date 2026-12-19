"""Offline checks of the early writing boundary with actual expansion and reconciliation."""
from copy import deepcopy
import time
import unittest
from unittest.mock import Mock, patch

from medharness.pipeline import Harness, State


EARLY = "The original measurement was lower in adults."
LATE = "The later measurement was higher in children."
PLAN = dict(queries=["measurements"], facets=["outcome"])


def finding(text, key):
    return dict(text=text, spans=[key + "#a0"])


class DraftAblationTests(unittest.TestCase):
    def setUp(self):
        h = self.h = Harness.__new__(Harness)
        h.cfg = dict(compose=dict(min_sentences=1, max_sentences=4, check_intervals=True),
                     policy=dict(name="s0", max_rounds=0), expansion=dict(spans=2),
                     focus=dict(max_chars=512, max_sentences=4), report_reader=dict(workers=1),
                     claim_verification=dict(workers=1), verifier=dict(base_url="unused", model="unused"))
        self.docs = ["1", "2"]
        self.checked = []
        self.accept = True
        h.llm = Mock()

        def retrieve(s, queries, tag, **kwargs):
            rid = len(s.rounds)
            s.rounds.append(dict(queries=queries, tag=tag))
            for key in self.docs[:rid + 1]:
                doc = s.docs.setdefault(key, dict(key=key, title="Trial", rounds={},
                                                  abstract=EARLY if key == "1" else LATE))
                doc["rounds"][str(rid)] = 1
            s.log("retrieve", time.time(), tag=tag)

        def select(s):
            if s.docs:
                sp = h.spans_of(s.docs["1"])[1]
                s.spans[sp["id"]] = sp
                s.evidence = [sp["id"]]
            s.log("select", time.time(), spans=list(s.evidence), pool=list(s.docs))

        def check(_, s, items, verifier):
            self.checked.append(deepcopy(items))
            results = {k: v if self.accept else None for k, v in items.items()}
            for k, row in results.items():
                s.log("claim_decision", time.time(), sentence_id=k, result=row)
            return results

        h.retrieve, h.select = retrieve, select
        self.enterContext(patch("medharness.claims.check", side_effect=check))
        self.enterContext(patch("medharness.result_memory.hints", return_value=""))
        self.enterContext(patch("medharness.expansion.expand", return_value=([dict(query="other study")], None)))
        self.enterContext(patch("medharness.adaptive.choose", side_effect=lambda _, q, c, n: (list(c), None)))
        self.window = self.enterContext(patch("medharness.focus.prepare_window", return_value=None))
        self.deep_writer = self.enterContext(patch("medharness.focus.compose", return_value=[]))
        self.enterContext(patch("medharness.report_reader.read", return_value={}))
        self.enterContext(patch("medharness.report_reader._ask", return_value=({"ids": []}, None, None)))

    def execute(self, arm, *writes):
        # Each entry is one actual generic writer call. 'None' produces an empty proposal.
        if arm:
            self.h.cfg["draft_ablation"] = arm
        self.checked.clear()
        self.h.llm.chat.reset_mock()
        self.h.llm.chat.side_effect = [
            (dict(sentences=[dict(text=v[0], evidence=[v[1]])] if v else []), {})
            for v in writes
        ]
        s = self.h.run("example", "How did measurements change?", plan=PLAN)
        self.assertEqual(self.h.llm.chat.call_count, len(writes))
        if arm in ("B", "C"):
            self.assertFalse(any(k.startswith("D") for check in self.checked for k in check))
            self.assertFalse(any(k.startswith("D") for e in s.events for k in e.get("selected", [])))
            audit, = [e for e in s.events if e["stage"] == "draft_ablation"]
            self.assertEqual(audit["arm"], arm)
            self.assertEqual(audit["draft_sentences"], int(arm == "B"))
            self.assertEqual(audit["retained"], ["1#a0"] if arm == "B" else [])
        return s

    def test_narrow_writer_gets_protected_lines_but_no_draft_candidates(self):
        for arm, expected in [(None, ["D1", "A1"]), ("B", ["A1"]), ("C", ["A1"])]:
            writes = [(LATE, "E1")] if arm == "C" else [(EARLY, "E1"), (LATE, "E2")]
            s = self.execute(arm, *writes)
            self.assertEqual(list(self.checked[0]), expected)
            self.assertEqual(self.checked[0]["A1"], finding(LATE, "2"))
            window, = [e for e in s.events if e["stage"] == "select" and "retained" in e]
            self.assertEqual(window["spans"], ["2#a0"] if arm == "C" else ["1#a0", "2#a0"])
            self.assertEqual([e["stage"] for e in s.events].count("intervals"), len(writes))
            self.assertEqual(s.events[-1]["stage"], "report_merge")
            if arm is None:
                self.assertFalse(any(e["stage"] == "draft_ablation" for e in s.events))
            else:
                self.assertEqual(list(s.events[-1]["options"].values()), [finding(LATE, "2")])

    def test_an_independently_generated_duplicate_receives_an_a_check(self):
        for arm, key in [(None, "D1"), ("B", "A1")]:
            self.execute(arm, (EARLY, "E1"), (EARLY, "E1"))
            self.assertEqual(self.checked, [{key: finding(EARLY, "1")}])

    def test_deep_route_preserves_b_citations_independently_of_prose(self):
        self.window.return_value = ("clinical", ["2"], [])
        self.deep_writer.return_value = [finding(LATE, "2")]
        for arm in ("B", "C"):
            s = self.execute(arm, *([(EARLY, "E1")] if arm == "B" else []))
            select, = [e for e in s.events if "retained_for_verification" in e]
            self.assertEqual(select["spans"], ["2#a0"])
            self.assertEqual(select["retained_for_verification"], ["1#a0"] if arm == "B" else [])
            self.assertEqual(self.checked, [{"A1": finding(LATE, "2")}])
            self.assertEqual(s.answer, [finding(LATE, "2")])

    def test_no_new_evidence_restores_first_window_for_late_verified_writing(self):
        self.docs = ["1"]
        for arm in ("B", "C"):
            writes = [(LATE, "E1")] if arm == "C" else [(EARLY, "E1"), (LATE, "E1")]
            s = self.execute(arm, *writes)
            fallback, = [e for e in s.events if e["stage"] == "draft_fallback"]
            self.assertEqual(fallback["reason"], "no expansion evidence")
            self.assertEqual(fallback["spans"], ["1#a0"])
            self.assertEqual(self.checked, [{"A1": finding(LATE, "1")}])
        self.window.assert_not_called()

    def test_empty_windows_and_empty_proposals_cannot_resurrect_draft(self):
        for deep in (False, True):
            self.window.return_value = ("clinical", [], []) if deep else None
            s = self.execute("B", (EARLY, "E1"), None)
            self.assertFalse(s.answer)
            self.assertFalse(any(self.checked))
            self.assertFalse(s.events[-1]["options"])
            self.assertFalse(any(e.get("kept_previous") for e in s.events))

    def test_empty_deep_proposal_gets_one_verified_generic_fallback(self):
        self.window.return_value = ("clinical", [], [])
        s = self.execute("B", (EARLY, "E1"), (LATE, "E2"))
        fallback, = [e for e in s.events if e["stage"] == "draft_fallback"]
        self.assertEqual(fallback["spans"], ["1#a0", "2#a0"])
        self.assertEqual(self.checked, [{"A1": finding(LATE, "2")}])

    def test_rejected_proposal_is_not_retried_or_exported_as_fallback(self):
        self.accept = False
        self.window.return_value = ("clinical", ["2"], [])
        self.deep_writer.return_value = [finding(LATE, "2")]
        s = self.execute("B", (EARLY, "E1"))
        self.assertFalse(s.answer)
        self.assertEqual(self.checked, [{"A1": finding(LATE, "2")}])
        self.assertFalse(any(e["stage"] == "draft_fallback" for e in s.events))

    def test_genuinely_empty_c_never_invents_evidence_or_calls_model(self):
        self.docs = []
        s = self.execute("C")
        self.assertFalse(s.evidence or s.answer or self.checked)
        self.assertFalse(self.deep_writer.called)

    def test_stale_checkpoints_and_extra_policy_rounds_are_rejected(self):
        self.h.cfg["draft_ablation"] = "C"
        for state in [State("q", "Q", answer=[finding(EARLY, "1")]),
                      State("q", "Q", events=[dict(stage="compose", answer=[])]),
                      State("q", "Q", events=[dict(stage="claim_decision", sentence_id="D1")])]:
            with self.assertRaises(ValueError):
                self.h.from_draft(state)
        self.h.cfg["policy"]["max_rounds"] = 1
        with self.assertRaises(ValueError):
            self.h.from_draft(State("q", "Q"))
