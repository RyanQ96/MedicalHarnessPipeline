import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock
from scripts import v3_exec as e

ITEM=dict(id='opaque',claim='The rate was 5%.',result=['The rate was 5%.'],context=['Adults.'],report_year=2020)
C=dict(fragment='5%',refs=['R1'],fact='The result states 5%.',relation='backed')


class Runner(unittest.TestCase):
    def test_rotation_and_cap(self):
        jobs=e.schedule([dict(ITEM,id=str(i)) for i in range(36)])
        orders=[tuple(x['arm'] for x in jobs[i:i+3]) for i in range(0,108,3)]
        self.assertEqual(orders,e.ORDERS*6)
        self.assertEqual(set(Counter(orders).values()),{6})
        for i in range(0,108,3):
            rows={r['arm']:r for r in jobs[i:i+3]}
            self.assertEqual(len({r['wire']['user_sha256'] for r in rows.values()}),1)
            self.assertEqual(rows['V3']['systemless_sha256'],rows['V3C']['systemless_sha256'])
        client=e.Client(jobs,SimpleNamespace())
        client.count=108
        with self.assertRaisesRegex(ValueError,'hard ceiling'):
            client.chat([],{},1536)

    def test_insertion_order(self):
        for out,good in [(dict(challenge=C,status='supported'),True),
                         (dict(status='supported',challenge=C),False),
                         (dict(challenge=dict(relation='backed',fragment='5%',refs=['R1'],fact='A'),status='supported'),False),
                         (dict(challenge=dict(C,fragment='other'),status='supported'),False),
                         (dict(challenge=dict(C,refs=['C1']),status='supported'),False),
                         (dict(challenge=C,status='unknown'),False)]:
            text=e.encode(out).decode()
            raw=e.encode(dict(model=e.MODEL,choices=[dict(message=dict(content=text,reasoning_content='private_marker'),
                                                          finish_reason='stop')],usage=dict(secret='private_marker')))
            for arm in ('V3','V3C'):
                rec=dict(arm=arm)
                val=e.public_only(raw,rec)
                self.assertEqual(rec['first_final_text'],text)
                self.assertEqual(e.encode(val),e.encode(out))
                self.assertNotIn('private_marker',e.encode(rec).decode())
                llm=Mock()
                llm.chat.return_value=(val,{'finish':'stop'})
                row=e.v3.verify(ITEM,llm,arm)
                self.assertEqual(row['accepted'],good)
                if not good:
                    self.assertTrue(row['error'])
                llm.chat.assert_called_once()

    def test_direct_and_truncation(self):
        client=Mock()
        client.chat.return_value=(dict(status='supported',refs=['R1'],reason=''),dict(finish='stop'))
        self.assertEqual(e.v3.verify(ITEM,client,'V0'),e.p5.verify(ITEM,client,mode='direct'))
        client.chat.return_value=(dict(challenge=C,status='supported'),dict(finish='length'))
        self.assertFalse(e.v3.verify(ITEM,client,'V3')['accepted'])
        client.chat.side_effect=TimeoutError()
        self.assertFalse(e.v3.verify(ITEM,client,'V3C')['accepted'])
        self.assertEqual(client.chat.call_count,4)

    def test_no_reorder(self):
        with self.assertRaises(ValueError):
            e.parse('{"status":1,"status":2}')
        cap=e.Capture()
        e.v3.verify(ITEM,cap,'V3')
        schema=e.parse(e.encode(cap.bodies[0]))['response_format']['json_schema']['schema']
        self.assertEqual(list(schema['properties']),['challenge','status'])
        self.assertEqual(list(schema['properties']['challenge']['properties']),['fragment','refs','fact','relation'])

    def test_locked_source(self):
        self.assertEqual(len(e.schedule(e.inputs())),108)
        self.assertIn('medharness/p5_role_verifier.py',e.provenance())
