"""Synthetic invariants and no-network input preflight."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from scripts import vr_exec as e

ITEM = dict(id='opaque',claim='In a report published in 2020, the rate was 5%.',
            result=['The rate was 5%.'],context=['Adults aged > 40.'],report_year=2020)


class Runner(unittest.TestCase):
    def test_roles(self):
        cap = e.Capture()
        for arm in e.vr.ARMS:
            e.vr.verify(ITEM,cap,arm)
        a,b = cap.bodies
        self.assertEqual(e.systemless(a), e.systemless(b))
        self.assertNotEqual(a,b)
        self.assertEqual(json.loads(a['messages'][1]['content']),
                         dict(claim=ITEM['claim'],R1=ITEM['result'][0],C1=ITEM['context'][0],Y=2020))
        self.assertEqual(a['max_tokens'],1536)
        self.assertEqual(a['reasoning_effort'],'low')
        self.assertEqual(a['messages'][0]['content'],e.p5._DIRECT)
        self.assertEqual(b['messages'][0]['content'],e.vr.V2_SYSTEM)

    def test_unchanged_gate(self):
        client = Mock()
        for refs, finish, good in [(['R1','Y'],'stop',True),(['C1','Y'],'stop',False),
                                    (['R1'],'stop',False),(['R1','Y'],'length',False)]:
            client.chat.return_value = (dict(status='supported',refs=refs,reason=''),dict(finish=finish))
            for a in e.vr.ARMS:
                self.assertEqual(e.vr.verify(ITEM,client,a)['accepted'],good)
        client.chat.side_effect = TimeoutError()
        self.assertFalse(e.vr.verify(ITEM,client,'V0')['accepted'])
        self.assertEqual(client.chat.call_count,9)

    def test_preblocked_and_ceiling(self):
        packets = [dict(ITEM,id=str(i)) for i in range(30)]
        jobs = e.schedule(packets, {'7':'invalid_result_title'})
        self.assertEqual(len(jobs),58)
        self.assertEqual([(r['id'],r['arm']) for r in jobs],
                         [(p['id'],a) for p in packets if p['id']!='7' for a in ('V0','V2')])
        for a in e.vr.ARMS:
            r = e.preblocked(packets[7],a)
            self.assertEqual((r['called'],r['accepted'],r['reason']), (False,False,'invalid_result_title'))
        c = e.Client(jobs,SimpleNamespace())
        c.count = 58
        with self.assertRaisesRegex(ValueError,'hard limit'):
            c.chat([],{},1536)

    def test_public_only(self):
        rec = {}
        out = dict(status='unknown',refs=[],reason='ambiguous')
        message = dict(content=json.dumps(out), reasoning_content='private_marker')
        raw = e.encode(dict(model=e.MODEL, choices=[dict(message=message,finish_reason='stop')],
                            usage=dict(prompt_tokens=10,completion_tokens=12,other='private_marker')))
        self.assertEqual(e.public_only(raw,rec),out)
        self.assertNotIn(b'private_marker',e.encode(rec))
        self.assertEqual(json.loads(rec['first_final_text']),out)

    def test_inputs(self):
        packets,blocked = e.inputs()
        self.assertEqual(len(e.schedule(packets,blocked)),58)
        self.assertIn('medharness/p5_role_verifier.py',e.source_hashes())
