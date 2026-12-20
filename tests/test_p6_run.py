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
