from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
import json

from scripts import p6d_run as d


def original(schema):
    return d.line(dict(response_format=dict(json_schema=dict(schema=schema)),
                       messages=[dict(role="user", content="Control é")])).encode()


class WireTest(TestCase):
    def test_plan(self):
        node = dict(properties={x: dict(type="string") for x in d.ORDER}, required=list(d.ORDER))
        raw = original(dict(properties=dict(rows=dict(items=node))))
        new = d.variant("plan", raw)
        self.assertNotEqual(raw, new)
        self.assertEqual(json.loads(raw), json.loads(new))
        actual = d.schema(json.loads(new))["properties"]["rows"]["items"]
        self.assertEqual(list(actual["properties"]), list(d.ORDER))
        self.assertEqual(actual["required"], node["required"])
        self.assertEqual(d.line(json.loads(new)).encode(), raw)

    def test_bound(self):
        raw = original(dict(properties=dict(sentences=dict(maxItems=10, minItems=1,
                              items=dict(properties=dict(text={}, source_ids={}))))))
        new = d.variant("write", raw)
        self.assertNotIn(b"maxItems", new)
        self.assertIn(b'"minItems":1', new)
        self.assertLess(new.index(b'"source_ids"'), new.index(b'"text"'))
        with self.assertRaises(ValueError):
            d.variant("write", new)

    def test_wire_and_order(self):
        msg = dict(content='{"rows":[{"id":"F2","result":null,"action":"omit"}]}')
        reply = dict(model=d.svc.QWEN, usage=dict(prompt_tokens=19, completion_tokens=24),
                     choices=[dict(finish_reason="stop", message=msg)])
        port = d.svc.PORTS[d.svc.QWEN]
        with TemporaryDirectory() as folder, patch.object(d,"BASE",Path(folder)), \
                patch.object(d,"HTTPConnection") as conn, patch.object(d.psutil,"Process") as proc:
            proc.return_value.net_connections.return_value = [Mock(status="LISTEN", laddr=("127.0.0.1",port))]
            resp = conn.return_value.getresponse.return_value
            resp.status = 200
            resp.read.return_value = json.dumps(reply).encode()
            payload = b'{"z":1,"a":2}'
            d.issue((2,port),"test",payload)
            self.assertEqual(payload, conn.return_value.request.call_args.args[2])
            record = d.load(d.BASE/"outputs/test.json")
            self.assertEqual(record["field_order"], [["id","result","action"]])
            with self.assertRaises(FileExistsError):
                d.issue((2,port),"test",payload)
            conn.return_value.request.assert_called_once()
