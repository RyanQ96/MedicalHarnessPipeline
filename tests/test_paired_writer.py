import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from medharness import evaluate, focus
from medharness.pipeline import State
from scripts.paired_writer import import_response, replay
from scripts.writer_comparison import exact_lines


class PairedWriterTest(unittest.TestCase):
    def setUp(self):
        self.s = State("q", "How does this work?",
                       docs={"one": dict(title="Paper", authors=["Author"], year=2026)},
                       spans={k: dict(id=k, key="one", text="Evidence " + k, view="abstract")
                              for k in ("a", "b", "hidden")},
                       evidence=["b", "a"], answer=[{"text": "Do not share"}])
        self.cfg = dict(focus=dict(max_sentences=10))
        self.reply = dict(sentences=[dict(text="This is a single complete test sentence.", evidence=["E1"])])

    def test_capture_preserves_roles_evidence_order_and_schema(self):
        p, _ = replay(self.s, "mechanism", self.cfg)
        self.assertEqual(p["messages"][0], dict(role="system", content=focus._WRITE))
        user = p["messages"][1]
        self.assertEqual(user["role"], "user")
        self.assertIn("[E1] Evidence b\n[E2] Evidence a", user["content"])
        self.assertNotIn("hidden", str(p))
        self.assertNotIn("Do not share", str(p))
        self.assertEqual(p["max_tokens"], 2048)
        schema = p["response_format"]["json_schema"]["schema"]["properties"]["sentences"]
        self.assertEqual(schema["items"]["properties"]["evidence"]["items"]["enum"], ["E1", "E2"])
        second, rows = replay(self.s, "mechanism", self.cfg, self.reply)
        self.assertEqual(p, second)
        self.assertEqual(rows[0]["spans"], ["b"])

    def test_rejects_invalid_lengths_and_unknown_citations(self):
        for ids in ([], ["E0"], ["E3"], ["E1"] * 7, "E1"):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                self.reply["sentences"][0]["evidence"] = ids
                replay(self.s, "mechanism", self.cfg, self.reply)
        with self.assertRaisesRegex(ValueError, "count"):
            replay(self.s, "mechanism", self.cfg, {"sentences": []})

    def test_rejects_changed_input_or_checkpoint(self):
        packet, _ = replay(self.s, "mechanism", self.cfg)
        record = dict(arm="G", qid="q", file_hash=evaluate.digest("fixed"), packet_hash=evaluate.digest(packet))
        with (tempfile.TemporaryDirectory() as root,
              patch("scripts.paired_writer.load_window", return_value=(self.s, "mechanism", self.cfg))):
            path = Path(root)
            (path / "request.txt").write_text("fixed")
            (path / "response.json").write_text(json.dumps(self.reply))
            self.assertEqual(len(import_response(path, record, path, "test").answer), 1)
            self.s.evidence.reverse()
            with self.assertRaisesRegex(ValueError, "input changed"):
                import_response(path, record, path, "test")
            (path / "request.txt").write_text("changed")
            with self.assertRaisesRegex(ValueError, "Request changed"):
                import_response(path, record, path, "test")

    def test_counts_distinct_same_paper_lines(self):
        self.s.spans["duplicate"] = dict(self.s.spans["a"], id="duplicate")
        self.s.answer = [{"spans": ["a", "b"]}, {"spans": ["a", "duplicate"]}]
        self.assertEqual(exact_lines(self.s, {("one", "Evidence a"), ("two", "Evidence b")}), (2, 1))
