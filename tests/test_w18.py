"""No network or reference labels required for the W18 prefix and cache tests."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from medharness import prompts
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w14_run import share_checks
from scripts.w18_run import prefix
from scripts.w18_measure import changes, path_fields


def draft(text):
    return dict(stage="compose", answer=[dict(text=text, spans=["p"])],
                usage=dict(prompt=3, completion=2, seconds=0.5))


class DraftPair(TestCase):
    def setUp(self):
        self.src = State("q", "?", evidence=["p"], docs={"one": {}},
                         events=[dict(stage="plan"), dict(stage="retrieve"),
                                 dict(stage="select", spans=["p"])]).to_json()
        self.history = deepcopy(self.src)
        self.history["docs"]["future"] = {}
        self.history["events"].extend([
            draft("first"), draft("second"), dict(stage="w14_step"),
            draft("third"), dict(stage="w14_step"), dict(stage="intervals")])

    def test_only_early_events_restored(self):
        first = prefix(self.src, self.history, "A", 1)
        third = prefix(self.src, self.history, "A", 3)
        self.assertEqual(first.answer[0]["text"], "first")
        self.assertEqual(third.answer[0]["text"], "third")
        self.assertEqual(first.events, third.events[:4])
        self.assertEqual(third.events[-1]["stage"], "w14_step")
        self.assertNotIn("future", first.docs)
        first.events[0]["side_effect"] = True
        self.assertNotIn("side_effect", third.events[0])
        self.assertNotIn("side_effect", self.src["events"][0])

    def test_graph_must_match_actual_window(self):
        self.history["events"].insert(3, dict(stage="question_links", sources=["p"]))
        self.assertEqual(prefix(self.src, self.history, "R", 1).events[3]["stage"], "question_links")
        with self.assertRaises(ValueError):
            prefix(self.src, self.history, "A", 1)
        self.history["events"][3]["sources"] = ["future"]
        with self.assertRaises(ValueError):
            prefix(self.src, self.history, "R", 1)

    def test_bad_prefix_and_unseen_citation(self):
        self.history["events"][3]["answer"][0]["spans"] = ["future"]
        with self.assertRaises(ValueError):
            prefix(self.src, self.history, "A", 3)
        self.history["events"][0]["plan"] = "different"
        with self.assertRaises(ValueError):
            prefix(self.src, self.history, "A", 1)

    def test_narrow_writer_is_not_an_early_rewrite(self):
        t = self.history
        t["events"].extend([dict(stage="expand", leads=[]),
                            dict(stage="select", retained=["p"], acquired=[], revisited=[], spans=["p"]),
                            dict(stage="route", kind="focused"), draft("updated"),
                            dict(stage="report_merge", papers=[], options={}, answer=[])])
        a = path_fields(t)
        self.assertEqual(a["proposal"][0]["text"], "updated")
        self.assertEqual(a["draft"][0]["text"], "third")
        self.assertEqual(a["extra_tokens"], 10)
        self.assertEqual(a["extra_seconds"], 1)
        self.assertFalse(changes(a, a)["final_changed"])

    def test_downstream_writer_cache_is_opt_in_and_exact(self):
        llm = LLM("http://unused", "demo")
        msgs = [dict(role="system", content=prompts.COMPOSE_SYSTEM)]
        out = ({}, dict(seconds=1, prompt=1, completion=1, finish="stop"))
        with patch.object(LLM, "chat", lambda *a: out), share_checks(include_compose=True) as counts:
            llm.chat(msgs)
            _, usage = llm.chat(msgs)
            self.assertTrue(usage["replayed"])
            self.assertEqual(usage["prompt"], 1)
            self.assertNotIn("replayed", llm.chat(msgs, temperature=0.7)[1])
            llm.chat(msgs, max_tokens=80)
        self.assertEqual(counts, {"request": 2, "reuse": 1})


class ReleaseTest(TestCase):
    def test_opt_in_graph_has_one_draft_without_audit(self):
        from medharness.cli import load_config
        config = load_config("configs/w18_single_graph.toml")
        old = load_config("configs/w17_candidate.toml")
        self.assertEqual(old["question_graph"], dict(early_recompositions=2, audit=True))
        self.assertEqual(config, dict(old, name=config["name"],
                                     question_graph=dict(early_recompositions=0, audit=False)))

    def test_supplement_is_blinded_and_separate(self):
        from scripts import w17_review, w18_review
        from scripts.w15_pilot import render
        key = w18_review.build_key()
        html = w18_review.PAGE.read_text()
        self.assertEqual(html, render(key))
        self.assertEqual([c["case_id"] for c in key["cases"]], ["R29"])
        self.assertNotEqual(key["packet_id"], w17_review.build_key()["packet_id"])
        self.assertNotRegex(html, r"(?i)W17_EXT|sentence_screen|comparators|qwen|reader_1|gpt-oss")
        case = key["cases"][0]
        self.assertNotIn("question", case["prompt"])
        self.assertEqual(len(case["prompt"]["evidence"]), 11)
