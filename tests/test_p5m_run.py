import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from scripts import p5m_run as r
from scripts.p5m_settings import probe


class RunnerTest(unittest.TestCase):
    def test_frozen_contract_on_synthetic(self):
        _, w, v = r.modules()
        obj = dict(sentences=[dict(text="One.", source_ids=["S1"])])
        flat = dict(question="Question", findings=[], sources={})
        body = r.request_body(w, "write", w.WRITE, flat, w.PROSE)
        self.assertEqual(body["messages"][1]["content"], r.line(flat))
        self.assertEqual(body["max_tokens"], 2048)
        check = r.request_body(w, "check", v.ATOM, obj, v.LOCAL)
        self.assertEqual(check["max_tokens"], 3072)
        self.assertEqual(check["reasoning_effort"], "low")
        self.assertEqual(len(r.tasks(r.SETTINGS)), 18)
        self.assertEqual(r.tasks(r.SETTINGS, True)[0][0], 3)
        self.assertCountEqual(r.tasks(r.SETTINGS), r.tasks(r.SETTINGS, True))

    def test_only_final_data_saved(self):
        body = probe("qwen_on")
        port = r.PORTS[r.QWEN]
        listener = Mock(status="LISTEN", laddr=(r.HOST, port))
        msg = dict(content='{"value":3}', reasoning_content="PRIVATE")
        reply = dict(model=r.QWEN, choices=[dict(finish_reason="stop", message=msg)],
                     usage=dict(prompt_tokens=20, completion_tokens=44))
        with TemporaryDirectory() as tmp, patch.object(r.psutil, "Process") as proc, \
                patch.object(r, "HTTPConnection") as connection:
            proc.return_value.net_connections.return_value = [listener]
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(reply).encode()
            path = Path(tmp) / "test.json"
            rec = r.issue((9, port), "qwen_on", body, path, synthetic=True)
            self.assertEqual(rec["result"], {"value": 3})
            self.assertNotIn("PRIVATE", path.read_text())
            with self.assertRaises(FileExistsError):
                r.issue((9, port), "qwen_on", body, path, synthetic=True)
            connection.return_value.request.assert_called_once()

    def test_foreign_listener(self):
        with TemporaryDirectory() as tmp, patch.object(r.psutil, "Process") as proc, \
                patch.object(r, "HTTPConnection") as connection:
            proc.return_value.net_connections.return_value = []
            out = r.issue((7, r.PORTS[r.QWEN]), "qwen_off", probe("qwen_off"),
                          Path(tmp) / "test.json", synthetic=True)
            self.assertFalse(out["meta"]["ok"])
            connection.return_value.request.assert_not_called()

    def test_caps_are_separate(self):
        with self.assertRaises(ValueError):
            r.parse({}, "qwen_on", max_tokens=3072, admission=True)
        with self.assertRaises(ValueError):
            r.parse({}, "gpt_low", max_tokens=3072)
        self.assertFalse(r.parse({}, "gpt_low", max_tokens=3072, admission=True)[1]["ok"])
