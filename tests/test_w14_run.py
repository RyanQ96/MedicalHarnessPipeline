"""Offline controls for shared drafts, action replay and deterministic response reuse."""
from copy import deepcopy
import time
import unittest
from unittest.mock import patch

from medharness import policy, prompts
from medharness.llm import LLM
from medharness.pipeline import State
from scripts import w14_run as exp


class Stub:
    pmc = None

    def retrieve(self, s, queries, tag):
        s.docs[tag] = dict(title=tag)
        s.rounds.append(dict(tag=tag))
        s.log("retrieve", time.time(), tag=tag)

    def select(self, s):
        s.evidence = [*s.evidence, s.rounds[-1]["tag"]]
        s.log("select", time.time(), spans=s.evidence)

    def compose(self, s, early_memory=None):
        if early_memory is None:
            early_memory = len(s.rounds) > 1
        if early_memory:
            s.log("result_memory", time.time(), sources=list(s.evidence))
        text = s.answer[0]["text"] + (" graph" if early_memory else " plain")
        s.answer = [dict(text=text, spans=list(s.evidence))]
        s.log("compose", time.time(), answer=s.answer)
        return early_memory


class MatchedTest(unittest.TestCase):
    def setUp(self):
        self.s = State("fake", "How?")
        self.s.spans["a"] = dict(key="a", text="draft")
        self.s.evidence = ["a"]
        self.s.answer = [dict(text="start", spans=["a"])]
        self.s.rounds = [dict(tag="initial")]
        self.h = Stub()

    def test_exact_replay_never_imports_early_graph(self):
        options = [[dict(kind="SEARCH_FACET", target="missing", query="gap")],
                   [dict(kind="SEARCH_COUNTER", target="other", query="null")]]
        before = deepcopy(self.s)
        with patch.object(policy, "propose", side_effect=options) as proposer:
            out = dict(exp.branches(self.h, self.s))
        self.assertEqual(self.s, before)
        self.assertEqual(set(exp.ARMS), set(out))
        self.assertEqual(proposer.call_count, 2)
        for n in "12":
            d, e = out["D" + n], out["E" + n]
            self.assertEqual(d.docs, e.docs)
            self.assertEqual(d.evidence, e.evidence)
            self.assertEqual(d.done, e.done)
            self.assertEqual(len(d.done), int(n))
            self.assertFalse(any(x["stage"] == "result_memory" for x in d.events))
            self.assertTrue(e.events[-1]["hints"])
            for arm in "BC":
                self.assertEqual(out[arm + n].evidence, self.s.evidence)
                self.assertEqual(out[arm + n].events[-1]["hints"], arm == "C")
        self.assertEqual(out["D2"].answer[0]["text"], "start plain plain")
        self.assertEqual(out["E2"].answer[0]["text"], "start graph graph")
        self.assertEqual(out["D1"].answer[0]["text"], "start plain")

    def test_stop_never_advances(self):
        with patch.object(policy, "propose", return_value=[]) as proposer:
            out = dict(exp.branches(self.h, self.s))
        proposer.assert_called_once()
        for k in "DE":
            self.assertEqual(out[k+"1"], out[k+"2"])
            self.assertEqual(out[k+"1"].answer, self.s.answer)
            self.assertEqual(out[k+"1"].events[-1]["prompt"], 0)

    def test_fulltext_alone_does_not_force_graph_in_e(self):
        def read(h, state, action):
            state.done.append("read")

        with patch.object(policy, "execute", side_effect=read), patch.object(
                policy, "propose", return_value=[dict(kind="READ_FULLTEXT", target="p")]):
            replay, _ = exp.acquire_pair(self.h, self.s, deepcopy(self.s), 1)
        for state in (self.s, replay):
            self.assertFalse(state.events[-1]["hints"])

    def test_cache_isolation_and_cost(self):
        calls = []

        def reply(client, *args):
            calls.append(args)
            return {"n": len(calls)}, dict(finish="stop", prompt=13, completion=8, seconds=1)

        client = LLM("http://unused", "demo")
        verifier = [dict(role="system", content="Verify")]
        writer = [dict(role="system", content=prompts.COMPOSE_SYSTEM + " test")]
        with patch.object(LLM, "chat", reply), exp.share_checks() as counts:
            x, _ = client.chat(verifier)
            x["n"] = -1
            y, usage = client.chat(verifier)
            self.assertEqual(y, dict(n=1))
            self.assertEqual(usage["prompt"], 13)
            self.assertTrue(usage["replayed"])
            client.chat(verifier, {"type": "object"})
            client.chat(verifier, temperature=0.7)
            client.chat(writer)
            client.chat(writer)
            self.assertEqual(counts["reuse"], 1)
            self.assertEqual(len(calls), 5)
