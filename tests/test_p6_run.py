"""Replay nontrivial routing with a fake transport. No GPU or real articles."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from test_p6_writer import Fake, material
from scripts import p6_run as run


class Replay(unittest.TestCase):
    def go(self, mods):
        fake = Fake()
        fake.reply.update(mods)
        pair = material()
        with TemporaryDirectory() as tmp, patch.object(run, "LOG", Path(tmp)):
            def request(path, req, body):
                response = fake(req)
                ok = response["finish"] == "stop"
                run.seal(path.with_suffix(".request"), body)
                run.seal(path.with_suffix(".json"), dict(meta={
                    "ok": ok, "finish": response["finish"], "prompt": 50, "completion": 10,
                    "request": run.signature(body), "error": None if ok else "truncated"},
                    result=response["value"]))
            stages = []
            for i in range(1, 6):
                if run.pending(1, pair, i):
                    stages.append(i)
                    run.walk(1, pair, i, request)
            frozen = run.walk(1, pair, 6)
            self.assertEqual(len(fake.log), len(frozen["replay_order"]))
            path = run.path_for(1, 1, 1).with_suffix(".request")
            path.write_text("{}")
            with self.assertRaisesRegex(ValueError, "schedule drift"):
                run.walk(1, pair, 6)
            return stages, frozen

    def test_equal_to_serial(self):
        stages, frozen = self.go({})
        self.assertEqual(stages, [1, 2, 3, 4, 5])
        self.assertEqual(frozen["result"], run.w.execute(*material(), Fake()))
        self.assertEqual(len(frozen["replay_order"]), 14)

    def test_skip_no_input(self):
        stages, frozen = self.go({run.w.planning.PLAN: "length"})
        self.assertEqual(stages, [1, 2])
        self.assertEqual(frozen["result"]["correction"]["state"], "empty_B")

    def test_skip_no_edit(self):
        stages, frozen = self.go({run.w.PATCH: "length"})
        self.assertEqual(stages, [1, 2, 3])
        self.assertEqual(frozen["result"]["correction"]["state"], "patch_failed")


class Wire(unittest.TestCase):
    def test_every_real_and_synthetic_cap_at_the_actual_http_boundary(self):
        tr = run.transport
        from unittest.mock import Mock
        from scripts.p5m_settings import probe
        import json
        with TemporaryDirectory() as d, patch.object(tr, "HTTPConnection") as conn, \
                patch.object(tr.psutil, "Process") as proc:
            response = conn.return_value.getresponse.return_value
            response.status = 200
            for n, (mode, cap, synthetic, admission) in enumerate((
                ("qwen_off", 128, True, False), ("gpt_low", 256, True, False),
                ("qwen_off", 2048, False, False), ("qwen_off", 1024, False, False),
                ("gpt_low", 3072, False, True))):
                data = dict(probe(mode), max_tokens=cap)
                if not synthetic:
                    data["messages"][0]["content"] = (run.w.io._verifier().ATOM if admission else
                                                       run.w.PATCH if cap == 1024 else run.w.WRITE)
                port = run.service.PORTS[data["model"]]
                with self.assertRaises(ValueError):
                    tr.issue((99, 31651), mode, data, Path(d) / "other.json",
                             synthetic=synthetic, admission=admission)
                with self.assertRaises(ValueError):
                    tr.issue((99, port), mode, dict(data, max_tokens=2048 if cap == 1024 else 1024),
                             Path(d) / "wrong.json", synthetic=synthetic, admission=admission)
                with self.assertRaises(ValueError):
                    tr.issue((99, port), mode, data, Path(d) / "incorrect.json",
                             synthetic=not synthetic, admission=admission)
                proc.return_value.net_connections.return_value = [Mock(status="LISTEN", laddr=(tr.HOST, port))]
                msg = dict(content='{"value":1}', reasoning_content="private" if mode == "gpt_low" else "")
                response.read.return_value = json.dumps(dict(model=data["model"], usage=dict(
                    prompt_tokens=64, completion_tokens=8), choices=[dict(finish_reason="stop",
                    message=msg)])).encode()
                path = Path(d) / f"{n}.json"
                got = tr.issue((99, port), mode, data, path, synthetic=synthetic, admission=admission)
                self.assertTrue(got["meta"]["ok"])
                self.assertNotIn("private", path.read_text())
                self.assertEqual(conn.return_value.request.call_args.args[2], run.line(data).encode())
                for other in (cap + 1, 0, 4096):
                    with self.assertRaises(ValueError):
                        tr.issue((99, port), mode, dict(data, max_tokens=other), Path(d) / "bad.json",
                                 synthetic=synthetic, admission=admission)
            self.assertEqual(conn.return_value.request.call_count, 5)
