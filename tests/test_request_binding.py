from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import time

from medharness import request_binding, scope_synthesis
from medharness.cli import load_config
from medharness.llm import LLM
from scripts.hybrid_run import one
from scripts.p1_run import Pair


class TestBoundChecks(TestCase):
    def setUp(self):
        cfg = load_config("configs/w15_recheck.toml")
        self.h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
        row = dict(text="The observed rate at 12 months was 32%.", spans=["1#a3"])
        self.p = dict(qid="masked", arm="control", question="What was the observed rate? Which safety events?",
                      candidates={"C1": row}, checked=["C1"], eligible=[], selected=[], prior_reviewed=[],
                      max_sentences=10, blocked=[], facets=[], docs={"1": dict(key="1", pmid="1",
                      title="A controlled study", year=2021)}, spans={"1#a3": dict(id="1#a3", key="1",
                      view="abstract", text=row["text"])}, answer=[dict(text="No safety events.", spans=["1#a3"])])
        self.replies = dict(preserve_pick=dict(request="observed rate", missing="Rate at follow-up", choice="C1"),
                            recheck_source=dict(supported=True), recheck_scope=dict(request=1, line=1),
                            recheck_novel=dict(decision="add"), recheck_limits=dict(compatible=True))
        self.calls = []
        self.truncate = None

    def ask(self, s, llm, stage, system, data, schema, limit):
        self.calls.append((stage, system, data, schema, limit))
        result = self.replies[stage]
        s.log(stage, time.time(), dict(prompt=28, completion=5, seconds=0.003,
              finish="length" if self.truncate == stage else "stop"), response=result, error=None)
        return result

    def pair(self, order=("P0", "P1")):
        before = deepcopy(self.p)
        result = Pair(self.ask).run(self.h, self.p, order)
        self.assertEqual(self.p, before)
        self.assertEqual(len(self.calls), result["actual"]["llm_calls"])
        return result

    def test_frozen_requests_same_and_common_source_blind(self):
        r = self.pair(("P1", "P0"))
        self.assertTrue(r["eligible"])
        self.assertEqual(len(self.calls), 8)
        self.assertEqual(set(self.calls[1][2]), {"claim", "evidence"})
        self.assertNotIn("observed rate?", str(self.calls[1][2]))
        gap = r["policies"]["P1"]["gap"]
        self.assertEqual(self.p["question"][gap["start"]:gap["end"]], gap["quote"])
        self.assertEqual([c[2]["selected_gap"] for c in self.calls[2:5]], [gap] * 3)
        self.assertEqual([c[2]["bound_request"] for c in self.calls[2:5]], [None, 1, 1])
        for c in self.calls[3:5]:
            self.assertEqual(c[2]["bound_request_text"], "What was the observed rate?")
            self.assertEqual(c[2]["question"], self.p["question"])
        expected = self.calls[:2] + self.calls[5:]
        self.calls = []
        with patch.object(scope_synthesis, "_call", self.ask):
            baseline = one(self.h, self.p)
        self.assertEqual(self.calls, expected)
        self.assertEqual(baseline["answer"], r["policies"]["P0"]["answer"])
        self.assertEqual(baseline["decision"], r["policies"]["P0"]["decision"])
        self.assertEqual(baseline["answer"], r["policies"]["P1"]["answer"])

    def test_wrong_request_does_not_switch(self):
        self.replies["recheck_scope"]["request"] = 2
        d = self.pair()["policies"]
        self.assertTrue(d["P0"]["decision"]["accepted"])
        self.assertEqual(d["P1"]["decision"]["stage"], "scope")
        self.assertEqual(d["P1"]["answer"], self.p["answer"])

    def test_no_new_answer_on_bad_or_repeated_anchor(self):
        self.p["question"] += " Was the observed rate high?"
        d = self.pair()["policies"]
        self.assertIsNone(d["P1"]["gap"])
        self.assertEqual(d["P1"]["answer"], self.p["answer"])
        self.assertIsNone(request_binding.bind("aba aba", {"request":"aba", "missing":"local"}))
        self.assertIsNone(request_binding.bind("   αβγ X", {"request":"εζη", "missing":"local"}))

    def test_multiclause_range_and_no_unbound_novelty(self):
        q = "  Which α group? What time?  "
        gap = request_binding.bind(q, dict(request="α group? What", missing="last visit in α"))
        self.assertEqual(gap.requests, (1, 2))
        self.assertEqual(q[gap.start:gap.end], gap.quote)
        with self.assertRaises(ValueError):
            request_binding.local_check("recheck_novel", {}, gap, 3)

    def test_global_quote_bound_to_exact_original_subquestion(self):
        q = self.p["question"]
        gap = request_binding.bind(q, dict(request=q, missing="events"))
        for stage in ("recheck_limits", "recheck_novel"):
            _, result = request_binding.local_check(stage, {"question": q}, gap, 2)
            self.assertEqual(result["bound_request_text"], "Which safety events?")
            with self.assertRaises(ValueError):
                request_binding.local_check(stage, {"question": q + " More?"}, gap, 2)

    def test_no_source_no_acceptance(self):
        self.replies["recheck_source"]["supported"] = False
        r = self.pair()
        self.assertFalse(r["eligible"])
        self.assertTrue(all(x["answer"] == self.p["answer"] for x in r["policies"].values()))

    def test_shared_truncation_and_empty_menu(self):
        self.truncate = "preserve_pick"
        r = self.pair()
        self.assertFalse(r["eligible"])
        self.assertTrue(all(x["decision"]["stage"] == "incomplete" for x in r["policies"].values()))
        self.calls = []
        self.p["checked"] = []
        self.assertFalse(self.pair()["eligible"])
        self.assertEqual(self.calls, [])

    def test_no_second_choice_after_shared_stop_or_failed_limits(self):
        self.replies["preserve_pick"]["choice"] = "STOP"
        self.assertFalse(self.pair()["eligible"])
        self.assertEqual(len(self.calls), 1)
        self.calls = []
        self.replies["preserve_pick"]["choice"] = "C1"
        self.replies["recheck_limits"]["compatible"] = False
        r = self.pair()
        self.assertTrue(r["eligible"])
        for x in r["policies"].values():
            self.assertEqual(x["decision"]["stage"], "restrictions")
            self.assertEqual(x["answer"], self.p["answer"])
