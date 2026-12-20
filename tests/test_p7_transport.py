"""P7 transport rehearsal using invented examples and memory-only replies."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import p7_run as run, p7_writer as w, p7_transport as tx
from scripts import p6_io
from scripts.p5_blind import load, seal
from test_p7_writer import project


class Toy:
    def encode(self, text, add_special_tokens=False):
        return SimpleNamespace(ids=[1] * len(text.split()))


class Loopback:
    """No sockets. Return public JSON in the order required by the contract."""
    calls = []
    status = 200

    def __init__(self, host, port, timeout):
        assert host == "127.0.0.1" and port in tx.PORTS.values()

    def request(self, verb, path, raw, headers):
        self.calls.append(raw)
        self.body = json.loads(raw)
        assert path == "/v1/chat/completions" and verb == "POST"

    def getresponse(self):
        return self

    def read(self):
        d = json.loads(self.body["messages"][1]["content"])
        if "cards" in d:
            order = self.body["response_format"]["json_schema"]["schema"]["properties"]["sentences"]["items"]
            row = dict(text="The outcomes differed.", uses=["U1", "U3"])
            value = dict(sentences=[{k:row[k] for k in order["properties"]}])
        elif "cases" in d:
            value = dict(sentences=[dict(index=r["index"], supported=True, defect="") for r in d["cases"]])
        else:
            value = dict(reject=[], residual_safe=True, defect="")
        msg = dict(role="assistant", content=json.dumps(value))
        if self.body["model"] == tx.GPT:
            msg["reasoning_content"] = "DO_NOT_PERSIST"
        return json.dumps(dict(model=self.body["model"], choices=[dict(finish_reason="stop", message=msg)],
                               usage=dict(prompt_tokens=90, completion_tokens=35))).encode()

    def close(self):
        pass


@contextmanager
def fake_service(model, number):
    assert run.supervisor.PORTS == tx.PORTS
    yield 123, tx.PORTS[model]
    seal(run.SERVICES / str(number) / "complete.json", dict(stage=number))


class Transport(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.enterContext(patch.object(run, "PAPER", self.path))
        (self.path/"transport.sha256").write_text("synthetic manifest")
        self.p, self.v = project()
        self.bodies = w.paired(self.p)
        self.owner = (123,tx.PORTS[tx.QWEN])
        listeners = [SimpleNamespace(status="LISTEN", laddr=(tx.HOST, p)) for p in tx.PORTS.values()]
        self.ps = self.enterContext(patch.object(tx.psutil, "Process"))
        self.ps.return_value.net_connections.return_value = listeners
        Loopback.calls = []
        self.enterContext(patch.object(tx, "HTTPConnection", Loopback))
        self.enterContext(patch.object(run.supervisor, "serving", fake_service))
        self.enterContext(patch.object(run, "Tokenizer", SimpleNamespace(from_file=lambda _:Toy())))
        for key, path in dict(DATA=self.path, SERVICES=self.path/"service", CALLS=self.path/"calls").items():
            self.enterContext(patch.object(run, key, path))

    def issue(self, name="B.write", raw=None):
        return tx.issue(self.path, self.owner, tx.QWEN, Toy(), name, raw or self.bodies["B"], self.bodies)

    def test_full_schedule_and_exact_replay(self):
        pairs = []
        expected = []
        for i in range(1,7):
            p,v = deepcopy((self.p,self.v))
            p["question"] = v["row"]["question"] = f"Item {i}"
            pairs.append((p,v))
            folder = self.path/"inputs"/str(i)
            folder.mkdir(parents=True)
            bodies = w.paired(p)
            for k in w.schedule(i)[0]:
                (folder/(k+".request")).write_bytes(bodies[k])
                expected.append(bodies[k])
            rows = [dict(text=c["text"], source_ids=c["source_ids"]) for c in p["cards"]]
            seal(folder/"R_export.json", p6_io._verifier().render(v["row"],rows,v["aliases"]))
        run.run(pairs)
        self.assertEqual(Loopback.calls[:12], expected)
        self.assertEqual(len(Loopback.calls),48)
        self.assertEqual(len(load(self.path / "results.lock")),153)
        for item in (self.path / "outputs").iterdir():
            self.assertTrue(all(e["order_match"] for e in load(item)["result"]["events"][:2]))
        run.finish(pairs,True)
        self.assertEqual(len(Loopback.calls),48)
        for path in (self.path/"calls").glob("*/*"):
            self.assertNotIn(b"DO_NOT_PERSIST",path.read_bytes())
        with self.assertRaises(ValueError):
            run.run(pairs)
        location = self.path/"calls"/"1"/"B.write.json"
        record = load(location)
        location.write_text(json.dumps(record,sort_keys=True))
        with self.assertRaisesRegex(ValueError, "Lost key order"):
            run.finish(pairs,True)

    def test_wrong_model_port_prompt_budget_or_stage_cannot_send(self):
        v = p6_io._verifier()
        good = w.wire("local", v.ATOM, {"cases":[{}]}, v.LOCAL)
        tx.check(tx.GPT, "R.local",good,{})
        for raw in [good.replace(b"3072",b"2048"),good.replace(b"low",b"high")]:
            with self.assertRaises(ValueError):
                tx.check(tx.GPT,"R.local",raw,{})
        with self.assertRaises(ValueError):
            self.issue(raw=self.bodies["A"])
        with self.assertRaises(ValueError):
            tx.check(tx.GPT,"A.write",self.bodies["A"],self.bodies)
        with self.assertRaises(ValueError):
            self.issue("R.local",good)
        with self.assertRaises(ValueError):
            run.stage([(self.p,self.v)]*6,2)
        self.owner = (123,tx.PORTS[tx.GPT])
        with self.assertRaises(ValueError):
            self.issue()
        self.owner = (123,tx.PORTS[tx.QWEN])
        self.ps.return_value.net_connections.return_value = []
        with self.assertRaises(ValueError):
            self.issue()
        self.assertEqual(Loopback.calls,[])

    def test_context_overflow_is_one_failed_attempt(self):
        huge = SimpleNamespace(encode=lambda *args,**kw:SimpleNamespace(ids=range(16000)))
        tx.issue(self.path,self.owner,tx.QWEN,huge,"A.write",self.bodies["A"],self.bodies)
        self.assertEqual(tx.replay(self.path,"A.write",self.bodies["A"])["finish"],"context_limit")
        with self.assertRaises(FileExistsError):
            self.issue("A.write",self.bodies["A"])
        self.assertEqual(Loopback.calls,[])

    def test_failure_never_calls_an_alternate(self):
        with patch.object(Loopback,"status",500):
            self.issue()
        self.assertEqual(len(Loopback.calls),1)
        self.assertEqual(tx.replay(self.path,"B.write",self.bodies["B"])["finish"],"http_status")

    def test_truncated_or_malformed_final_does_not_expose_private_fields(self):
        body = json.loads(self.bodies["A"])
        for reason,content in (("length","partial"),("stop",'{"bad":"value"}'),("stop",'{"analysis":"x"}')):
            reply = dict(model=tx.QWEN,usage=dict(prompt_tokens=100,completion_tokens=50),
                         choices=[dict(finish_reason=reason,message=dict(content=content))])
            value,meta = tx.parse_final(reply,body)
            self.assertIsNone(value)
            self.assertFalse(meta["ok"])
