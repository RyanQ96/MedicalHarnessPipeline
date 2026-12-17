"""Synthetic W8 trace, coverage and cache checks without any corpus, model or network."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from medharness import export
from scripts import w8_metrics as metrics


class TestMetrics(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run = Path(tmp.name)
        self.gold = self.run / "targets.jsonl"
        self.path = self.run / "traces" / "EXAMPLE_01.json"
        self.path.parent.mkdir()
        self.g = dict(qid="EXAMPLE_01", question="What changed?",
                      nuggets=[dict(id="n1", text="Improvement."), dict(id="n2", text="No change.")])
        self.trace = dict(qid=self.g["qid"], question=self.g["question"],
                          answer=[dict(text=f"Sentence {i}.", spans=["s"]) for i in range(1, 4)],
                          docs={"D": dict(pmid="17", abstract="Clinical findings.")},
                          spans={"s": dict(key="D", text="Clinical findings.")},
                          events=[dict(stage=stage, usage=dict(prompt=5, completion=3))
                                  for stage in ("compose", "focus_write", "verify")],
                          cost=dict(prompt_tokens=15, completion_tokens=9))
        row = export.render(SimpleNamespace(**self.trace), "team", "example")
        (self.run / "answers.jsonl").write_text(json.dumps(row))
        (self.run / "manifest.json").write_text(json.dumps(dict(n=1, errors=0)))
        self.gold.write_text(json.dumps(self.g))
        self.path.write_text(json.dumps(self.trace))
        self.payloads = []

        def fake_review(llm, trace):
            self.assertFalse(hasattr(trace, "nuggets"))
            checks = [dict(sentence=i, support="partial" if i == 1 else "full", overreach=i == 3,
                           contributes={"r1": True}, on_target=i != 1, adds_information=i != 3)
                      for i in range(1, 4)]
            return dict(sentences=checks, counts=dict(sentences=3, overreach=1, citation_links=3,
                        noncontributing_links=0, full=2, partial=1, none=0, contradiction=0, on_target=2,
                        no_new_content=1))

        def fake_judge(payload):
            self.payloads.append(payload)
            hit = payload["target"] == "Improvement."
            return dict(supported=hit, ids=[1] if hit else [], key="mock", reason="test")

        self.review = self.enterContext(patch.object(metrics.w7, "review", side_effect=fake_review))
        self.enterContext(patch.object(metrics, "CachedJudge", return_value=fake_judge))
        self.enterContext(patch.object(metrics.LLM, "chat", side_effect=AssertionError("no network")))

    def score(self, prior=None):
        return metrics.score(self.run, self.gold, self.run / "cache", workers=2, quality_from=prior)

    def test_filters_and_retains_original_sentence_ids_and_costs(self):
        self.assertEqual(metrics.fact_id("PMT2_2", "n3"), "2.3")
        report = self.score()
        self.assertEqual(report["totals"], dict(hits=["1.1"], reference=2, covered=1, supported=2,
                                              sentences=3, relevant=2, overreach=1, repeats=1, eligible=1,
                                              gen_tokens=24, focus_prompt_tokens=5))
        q = report["questions"][0]
        self.assertEqual(q["eligible"], [2])
        self.assertEqual(q["targets"][0]["sentences"], [2])
        self.assertEqual(q["targets"][1]["sentences"], [])
        self.assertEqual(len(self.payloads), 2)
        for payload in self.payloads:
            self.assertEqual(payload["passages"], {"1": "Sentence 2."})

    def test_reuse_requires_both_hashes_and_consistent_quality(self):
        report = self.score()
        prior = self.run / "prior.json"
        prior.write_text(json.dumps(report))
        self.assertEqual(self.score(prior)["totals"], report["totals"])
        self.review.assert_called_once()
        for field in ("trace", "answer"):
            stale = json.loads(json.dumps(report))
            stale["questions"][0]["hashes"][field] = "wrong"
            prior.write_text(json.dumps(stale))
            with self.assertRaisesRegex(ValueError, "Stale"):
                self.score(prior)
        report["questions"][0]["quality"]["counts"]["on_target"] = 3
        prior.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "relevance"):
            self.score(prior)
        self.assertEqual(len(self.payloads), 4)

    def test_inconsistent_run_fails_before_inference(self):
        self.g["nuggets"].append(self.g["nuggets"][0])
        self.gold.write_text(json.dumps(self.g))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.score()
        self.g["nuggets"].pop()
        self.gold.write_text(json.dumps(self.g))
        self.trace["cost"]["completion_tokens"] += 1
        self.path.write_text(json.dumps(self.trace))
        with self.assertRaisesRegex(ValueError, "token"):
            self.score()
        self.trace["answer"][0]["text"] = "Changed."
        self.path.write_text(json.dumps(self.trace))
        with self.assertRaisesRegex(ValueError, "answer"):
            self.score()
        self.review.assert_not_called()
