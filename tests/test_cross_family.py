"""Offline tests for the fixed W2 read and three-way agreement."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import cross_family as cross


class CrossFamilyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "reviews.jsonl"
        self.row = dict(id="hidden", task="support", question="private context",
                        excerpts=["Pain fell."], claim="Pain fell.", decision=None)

    def test_blind_prompt_and_resume(self):
        final = dict(focus="Pain", quote="Pain fell", reason="Direct.", decision=True)
        reply = dict(model=cross.MODEL, usage=dict(prompt_tokens=51, completion_tokens=15),
                     choices=[dict(finish_reason="stop", message=dict(content=json.dumps(final)))])
        with patch.object(cross, "localhost", side_effect=[dict(model_path=cross.REVISION), reply]) as post:
            reviews = cross.collect([self.row], self.path, 1)
            body = post.call_args.args[1]
            self.assertEqual(body["messages"][0]["content"], cross.calibration.RUBRIC)
            self.assertEqual(json.loads(body["messages"][1]["content"]),
                             dict(premise=["Pain fell."], target="Pain fell."))
            self.assertEqual(cross.collect([self.row], self.path, 1), reviews)
            self.assertEqual(post.call_count, 2)
        self.assertTrue(reviews[0]["anchored"])
        reviews[0]["usage"]["revision"] = "old"
        self.path.write_text(json.dumps(reviews[0]))
        with self.assertRaisesRegex(ValueError, "Stale"):
            cross.collect([self.row], self.path, 1)

    def test_changed_inputs_or_wrong_server(self):
        self.path.write_text(json.dumps(self.row))
        with self.assertRaisesRegex(ValueError, "Changed W2"):
            cross.frozen(self.path.parent, "reviews")
        self.path.unlink()
        with patch.object(cross, "localhost", return_value=dict(model_path="wrong")) as post:
            with self.assertRaisesRegex(ValueError, "snapshot"):
                cross.collect([self.row], self.path, 1)
            post.assert_called_once_with("/model_info")

    def test_loopback_rejects_redirects(self):
        connection = Mock()
        connection.getresponse.return_value.status = 302
        with patch.object(cross, "HTTPConnection", return_value=connection) as client:
            with self.assertRaisesRegex(RuntimeError, "302"):
                cross.localhost("/v1/chat/completions", {})
            client.assert_called_once_with("127.0.0.1", 30003, timeout=180)
            connection.request.assert_called_once()
            connection.close.assert_called_once()

    def test_join_by_id_and_inverse_probability_weights(self):
        keys = [dict(id="a", task="match", v2=True, stratum="yes", sampled=1, population=1, probability=1),
                dict(id="b", task="match", v2=False, stratum="no", sampled=1, population=4, probability=.25)]
        writer = [dict(id="b", decision=False, anchored=True), dict(id="a", decision=True, anchored=True)]
        model = [dict(id="a", decision=False, anchored=True), dict(id="b", decision=False, anchored=True)]
        stats = cross.compare(keys, writer, model)
        self.assertEqual(stats["paired"]["match"]["observed_writer_cross_by_v2_stratum"],
                         {"yes": {"10": 1}, "no": {"00": 1}})
        self.assertAlmostEqual(stats["paired"]["match"]["weighted_writer_cross_agreement"], .8)
        self.assertEqual(stats["v2_writer"]["match"]["agreement"], 1)
        self.assertAlmostEqual(stats["v2_cross"]["match"]["agreement"], .8)
        for invalid in [model[:1], [model[0], model[0]]]:
            with self.assertRaisesRegex(ValueError, "one review"):
                cross.compare(keys, writer, invalid)
