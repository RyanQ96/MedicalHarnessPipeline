"""Paired retrieval and selection tests without a model, corpus or GPU."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, call, patch

from medharness.cli import load_plans
from medharness.pipeline import Harness, State, candidate_pool


def article(key, **fields):
    return dict(pmid=key, title=f"Pancreatic cancer treatment in population {key}", **fields)


def harness():
    h = Harness.__new__(Harness)
    h.cfg = dict(retrieval=dict(k_per_query=20, pmc_passages_per_query=20, docs=2, docs_per_round=1),
                 rerank=dict(depth=2, rank_constant=10, weight=2.0),
                 select=dict(spans=4, max_per_doc=1, read_extra=1, sentence_depth=4),
                 compose={}, policy=dict(name="s0"))
    h.pubmed, h.encoder, h.pmc = Mock(), Mock(), None
    return h


class RankPipelineTests(unittest.TestCase):
    def test_bounded_rerank_keeps_raw_rrf_and_round_quotas(self):
        h = harness()
        h.pubmed.search.side_effect = [[article("1"), article("2"), article("3")], [article("1"), article("4")]]
        h.encoder.score.side_effect = [[-1., 5.], [0., 1.]]
        state = State("q", "Pancreatic cancer", plan=dict(min_year=None))
        h.retrieve(state, ["query"], "initial")
        self.assertEqual(state.events[0]["rerank"]["keys"], ["1", "2"])
        self.assertEqual(state.events[0]["rerank"]["logits"], [-1., 5.])
        self.assertEqual([key for key, score in state.events[0]["top"]], ["2", "1", "3"])
        self.assertAlmostEqual(state.docs["2"]["rounds"]["0"], 1/12 + 2/11)
        self.assertAlmostEqual(state.docs["3"]["rounds"]["0"], 1/13)  # outside the encoder shortlist
        h.retrieve(state, ["mortality"], "SEARCH_FACET")
        self.assertEqual(h.encoder.score.call_args_list, [
            call("Pancreatic cancer", [article("1")["title"], article("2")["title"]]),
            call("Pancreatic cancer mortality", [article("1")["title"], article("4")["title"]]),
        ])
        self.assertAlmostEqual(state.docs["1"]["rrf"], 2/61)
        self.assertAlmostEqual(state.docs["2"]["rrf"], 1/62)
        self.assertAlmostEqual(state.docs["3"]["rrf"], 1/63)
        pool = candidate_pool(state.docs, len(state.rounds), first=2, per_round=1)
        self.assertEqual([d["key"] for d in pool], ["2", "1", "4"])

    def test_eligibility_precedes_rerank_and_only_best_passage_is_sent(self):
        h = harness()
        h.pmc = Mock()
        h.pubmed.search.return_value = [article("1", pub_types=["Retracted Publication"]),
                                        article("2", year=2018), article("3", year=2021, abstract="Abstract")]
        h.pmc.search.return_value = [
            dict(pmid="3", pmcid="PMC3", pid="PMC3:1", text="Unrelated introduction"),
            dict(pmid="3", pmcid="PMC3", pid="PMC3:2", text="Pancreatic cancer survival"),
        ]
        h.encoder.score.return_value = [0.5]
        state = State("q", "Pancreatic cancer", plan=dict(min_year=2020))
        with patch("medharness.pipeline.index.year_range"):
            h.retrieve(state, ["query"], "initial")
        self.assertEqual(list(state.docs), ["3"])
        self.assertAlmostEqual(state.docs["3"]["rrf"], 2/61)
        h.encoder.score.assert_called_once_with("Pancreatic cancer",
                                                [article("3")["title"] + " Abstract Pancreatic cancer survival"])

    def test_sentence_depth_context_caps_and_source_order(self):
        h = harness()
        # Only titles match the query. Results remain eligible, titles are context only.
        body = [f"Outcomes improved in cohort number {i}." for i in range(5)]
        state = State("q", "Pancreatic cancer", plan=dict(queries=[], facets=[]), rounds=[{}])
        for key, sentences in [("1", body[:3]), ("2", body[3:])]:
            doc = h._doc(article(key, abstract="\n".join(sentences)))
            doc.update(rounds={"0": 1.0}, read=key == "1")
            state.docs[key] = doc
        h.encoder.score.return_value = [0., 1., 2., 3.]
        h.select(state)
        contexts = [article("1")["title"] + " " + text for text in body[:3]]
        contexts.append(article("2")["title"] + " " + body[3])
        h.encoder.score.assert_called_once_with(state.question, contexts)
        self.assertEqual(state.events[-1]["sentence_logits"], {"1#a0": 0., "1#a1": 1., "1#a2": 2., "2#a0": 3.})
        self.assertEqual(state.evidence, ["1#a1", "1#a2", "2#a0"])
        self.assertEqual([state.spans[sid]["text"] for sid in state.evidence], body[1:4])
        # Without the full-text reread allowance the first article has only one slot.
        state.docs["1"]["read"] = False
        h.select(state)
        self.assertEqual(state.evidence, ["1#a2", "2#a0"])

    def test_replay_checks_question_identity_and_skips_planner(self):
        questions = [("q", "Tumor staging")]
        plan = dict(queries=["diagnosis"], facets=["stage"], min_year=None)
        row = dict(qid="q", question="Tumor staging", plan=plan)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plans.jsonl"
            for rows in [[row, row], [dict(row, qid="old")], [dict(row, question="Different")],
                         [dict(row, plan=dict(plan, queries="wrong"))], [dict(row, plan=dict(plan, min_year=2020))],
                         [dict(row, plan=dict(plan, answer="leaked"))]]:
                with self.subTest(rows=rows), self.assertRaises(ValueError):
                    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
                    load_plans(path, questions)
            path.write_text(json.dumps(row))
            replay = load_plans(path, questions)["q"]
        h = harness()
        h.plan = Mock()
        h.pubmed.search.return_value = []
        h.encoder.score.return_value = []
        state = h.run(*questions[0], plan=replay)
        h.plan.assert_not_called()
        self.assertTrue(state.events[0]["replay"])
        self.assertEqual(state.events[1]["queries"], ["diagnosis", "Tumor staging"])
        state.plan["queries"].append("local change")
        self.assertEqual(replay, plan)
