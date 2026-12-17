"""Offline tests of experiment isolation and model inputs."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from medharness.evaluate import digest
from scripts import benchmark_judges as bench
from scripts.coverage_controls import cases


class BenchmarkTests(unittest.TestCase):
    def test_settings_and_transcript(self):
        response = {"model": "Qwen/Qwen4-test", "usage": {"prompt_tokens": 10, "completion_tokens": 20},
                    "choices": [{"finish_reason": "stop", "message": {"reasoning_content": "omit",
                                                                     "content": '{"decision":true}'}}]}
        with patch.object(bench.LocalJudge, "request", return_value={"model_path": "/tmp/pinned"}):
            llm = bench.LocalJudge(1, response["model"], "pinned", "high")
            with self.assertRaises(ValueError):
                bench.LocalJudge(1, response["model"], "different", "high")
        llm.request = Mock(return_value=response)
        out, cost = llm.chat([], {}, 512)
        self.assertTrue(out["decision"])
        self.assertEqual(cost["reasoning_chars"], 4)
        self.assertNotIn("omit", json.dumps(cost))
        request = llm.request.call_args.args[1]
        self.assertIs(request["skip_special_tokens"], False)
        self.assertEqual(request["chat_template_kwargs"]["reasoning_effort"], "high")
        response["choices"][0]["finish_reason"] = "length"
        with self.assertRaises(ValueError):
            llm.chat([], {}, 512)
        self.assertEqual(llm.request.call_count, 3)

    def test_resume(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.jsonl"
            work = Mock(return_value={"verdict": True})
            for _ in range(2):
                bench.run_cached(path, {"k": 1}, {"effort": "high"}, work, 1)
            work.assert_called_once_with(1)
            for tasks, level in (({"k": 1}, "low"), ({"k": 2}, "high")):
                with self.assertRaises(ValueError):
                    bench.run_cached(path, tasks, {"effort": level}, work, 1)

    def test_fixed_claims_do_not_import_decisions(self):
        row = dict(metadata={"info_need_id": "q"}, sentences=[{"sentence1": {"text": "A"}}], references=[])
        g = {"qid": "q"}
        old = dict(answer_hash=digest(row), gold_hash=digest(g), claims=[
            {"sentence": 1, "text": "A", "nuggets": ["secret"], "supported": True}])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path / "q.json").write_text(json.dumps(old))
            tasks = bench.fixed_claims([row], [g], path)
            self.assertEqual(tasks["q/1"][1], {"sentence": 1, "text": "A"})
            with self.assertRaises(ValueError):
                bench.fixed_claims([dict(row, references=[{}])], [g], path)

    def test_leave_one_out_retains_only_remaining_sentences_and_excerpts(self):
        gold = dict(qid="dev", nuggets=[
            dict(id=k, source_span="text-" + k, source_pmid=k, text=k) for k in ("a", "b")])
        positive, negative, _, _ = list(cases([gold]))
        self.assertEqual(len(positive[1]["sentences"]), 2)
        self.assertEqual(negative[0]["nuggets"][0]["text"], "a")
        self.assertEqual(negative[1]["references"], [
            {"reference_id": "1", "record_id": "PMID: b", "ref_excerpt": "text-b"}])
        self.assertEqual(negative[1]["sentences"][0]["sentence1"]["text"], "b")
