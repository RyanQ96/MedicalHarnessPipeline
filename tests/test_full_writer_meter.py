from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from medharness.llm import LLM
from medharness.pipeline import Harness
from scripts import full_writer_meter as m


IDS = tuple(f"test{i}" for i in range(6))
Q = "Qwen/Qwen3.5-35B-A3B"
G = "openai/gpt-oss-20b"
SECRET = "Test prompt and response"
SCHEMA = {"type": "object", "properties": {"z": {}, "a": {}}}


def client(port=32571, model=Q):
    return LLM(f"http://127.0.0.1:{port}", model, timeout=7,
               reasoning_effort="low" if model == G else None)


def answer(req, timeout):
    body = json.loads(req.data)
    content = {"message": {"content": json.dumps({"z": SECRET, "a": 9}),
                           "reasoning_content": SECRET}, "finish_reason": "stop"}
    stream = io.BytesIO(json.dumps(dict(model=body["model"], choices=[content],
                                        usage=dict(prompt_tokens=13, completion_tokens=8))).encode())
    stream.status = 200
    return stream


def call(llm):
    return llm.chat([{"role": "user", "content": SECRET}], SCHEMA, 22, 0.25, retries=11)


class MeterTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "attempts"
        self.h = object.__new__(Harness)

    @contextmanager
    def run_with(self, fn, dispatch=answer, check=lambda: None):
        def fake_run(h, qid, question, plan=None):
            return fn(qid)

        with (patch.object(Harness, "run", fake_run),
              patch.object(m, "_open", side_effect=dispatch) as transport,
              m.meter(self.folder, IDS, check)):
            yield transport

    def read(self, name="0001.json"):
        return json.loads((self.folder / name).read_bytes())

    def test_nested_submit_map_and_restore(self):
        def job(q):
            with ThreadPoolExecutor(2) as workers:
                return list(workers.map(call, [client(), client(32572, G)]))

        old = (ThreadPoolExecutor.submit, Harness.run, LLM.chat, urlopen)
        with self.run_with(job) as transport, ThreadPoolExecutor(3) as pool:
            futures = [pool.submit(self.h.run, qid=q, question=SECRET) for q in IDS]
            for f in futures:
                for value, usage in f.result():
                    self.assertEqual(value, {"z": SECRET, "a": 9})
                    self.assertEqual(usage["completion"], 8)
            self.assertEqual(transport.call_count, 12)
        self.assertEqual(old, (ThreadPoolExecutor.submit, Harness.run, LLM.chat, m.request.urlopen))
        rows = [json.loads(p.read_bytes()) for p in self.folder.glob("*.json")]
        self.assertEqual(len(rows), 12)
        self.assertCountEqual([(r["qid"], r["ordinal"]) for r in rows],
                              [(q, i) for q in IDS for i in (1, 2)])
        for row in rows:
            start = self.read(f"starts/{row['index']:04d}.json")
            self.assertLessEqual(start.items(), row.items())
            self.assertNotIn(SECRET, json.dumps(row))
            self.assertEqual((row["prompt"], row["completion"], row["status"], row["finish"], row["error"]),
                             (13, 8, 200, "stop", None))
        with self.assertRaises(FileExistsError), m.meter(self.folder, IDS, lambda: None):
            self.fail()

    def test_exact_main_request(self):
        with patch.object(m.request, "urlopen", side_effect=answer) as plain:
            original = call(client())
        with self.run_with(lambda _: call(client())) as actual:
            value = self.h.run(IDS[0], SECRET)
        req, timeout = actual.call_args.args
        self.assertEqual(req.data, plain.call_args.args[0].data)
        self.assertEqual(timeout, plain.call_args.kwargs["timeout"])
        self.assertEqual(value[0], original[0])
        self.assertEqual(self.read()["request"], sha256(req.data).hexdigest())

    def test_no_retry_and_account_error(self):
        with self.run_with(lambda _: call(client()), TimeoutError(SECRET)) as transport:
            with self.assertRaises(RuntimeError):
                self.h.run(IDS[0], SECRET)
            transport.assert_called_once()
        self.assertEqual(self.read()["error"], "TimeoutError")
        self.assertIsNone(self.read()["completion"])
        self.assertNotIn(SECRET, json.dumps(self.read()))

    def test_port_model_mismatch(self):
        with self.assertRaises(m.MeterError), self.run_with(lambda _: call(client(32572))) as transport:
            self.h.run(IDS[0], SECRET)
        transport.assert_not_called()
        self.assertEqual(self.read("fatal.json")["reason"], "invalid_endpoint")

    def test_preflight_failure(self):
        def check():
            raise RuntimeError(SECRET)
        with self.assertRaises(RuntimeError), self.run_with(lambda _: call(client()), check=check) as transport:
            self.h.run(IDS[0], SECRET)
        transport.assert_not_called()
        self.assertEqual(self.read("fatal.json")["reason"], "check_failed")
        self.assertFalse(list((self.folder / "starts").iterdir()))

    def test_budget_and_caught_error(self):
        with (patch.object(m, "_PER_QUESTION", 1), self.assertRaises(m.MeterError),
              self.run_with(lambda _: [call(client()), call(client())]) as transport):
            with self.assertRaises(m.MeterError):
                self.h.run(IDS[0], SECRET)
        transport.assert_called_once()
        self.assertEqual(self.read("fatal.json")["reason"], "budget")

    def test_batch_cap(self):
        with (patch.object(m, "_TOTAL", 1), self.assertRaises(m.MeterError),
              self.run_with(lambda _: call(client())) as transport):
            self.h.run(IDS[0], SECRET)
            self.h.run(IDS[1], SECRET)
        transport.assert_called_once()

    def test_duplicate_run(self):
        with self.assertRaises(m.MeterError), self.run_with(lambda _: call(client())) as transport:
            self.h.run(IDS[0], SECRET)
            self.h.run(IDS[0], SECRET)
        transport.assert_called_once()

    def test_forbid_replay(self):
        with self.assertRaises(m.MeterError), self.run_with(lambda _: call(client())) as transport:
            self.h.run(IDS[0], SECRET, plan={})
        transport.assert_not_called()

    def test_oom_is_fatal(self):
        err = HTTPError("local", 500, "failure", {}, io.BytesIO(b"CUDA out of memory"))
        with self.assertRaises(m.MeterError), self.run_with(lambda _: call(client()), err) as transport:
            with self.assertRaises(RuntimeError):
                self.h.run(IDS[0], SECRET)
        transport.assert_called_once()
        self.assertEqual(self.read("fatal.json")["reason"], "oom")
        self.assertEqual(self.read()["status"], 500)

    def test_redirect_not_followed(self):
        self.assertIsNone(m._NoRedirect().redirect_request(None, None, None, None, None, None))
        err = HTTPError("local", 302, "redirect", {}, io.BytesIO())
        with self.assertRaises(RuntimeError), self.run_with(lambda _: call(client()), err) as transport:
            self.h.run(IDS[0], SECRET)
        transport.assert_called_once()
        self.assertEqual(self.read("fatal.json")["reason"], "redirect")

    def test_no_unbound_request(self):
        with self.assertRaises(m.MeterError), self.run_with(lambda _: None) as transport:
            with m.request.urlopen(Request("http://127.0.0.1:32571/v1/chat/completions")):
                self.fail()
        transport.assert_not_called()
