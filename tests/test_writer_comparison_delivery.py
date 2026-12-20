"""Stage accounting with no endpoints; only temporary simulated outputs are created."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from scripts import comparison_delivery as arm, writer_delivery_run as run
from test_writer_delivery import Reply, state_fixture


class Continuation(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.sent=[]
        self.fail=set()
        for ctx in [patch.object(arm,'OUT',self.root),patch.object(arm,'check_ports'),patch.object(arm.ports,'empty_ports'),
                    patch.object(run,'serve',self.stub),patch.object(run,'HTTPConnection',side_effect=AssertionError('network')),
                    patch.object(run.supervisor,'serving',side_effect=AssertionError('GPU'))]:
            ctx.start()
            self.addCleanup(ctx.stop)
        self.cfg=run.load_config('configs/w15_recheck.toml')
        self.items=[]
        for i in range(1,7):
            state=state_fixture()
            state.qid='case'+str(i)
            raw=run.writers(state)['B0']
            reply=Reply()('write',raw)
            baseline=run.render(state,self.cfg)
            b0={'outcome':{'candidate':[dict(text=reply['value']['sentences'][0]['text'],
                   spans=['PMC900:2.s1','101#a1','101#a0'])]}}
            self.items.append((state,baseline,b0,raw,reply))
        self.lock=arm.plan(self.items,'fixed',True)

    def stub(self,model,number,job):
        self.assertEqual(model,[run.QWEN,run.GPT][number-1])
        self.assertEqual(run.PORTS[model],[31331,31332][number-1])
        def submit(label,raw,body):
            self.assertEqual(body['model'],model)
            self.assertEqual(number==1,label.endswith('.complete'))
            self.assertFalse(label.endswith('.write'))
            self.sent.append(label)
            if label in self.fail:
                return dict(meta=dict(model=model,ok=False,error='truncated',prompt=20,completion=2048),value=None)
            if number==1:
                data=json.loads(body['messages'][1]['content'])
                value={p['position']:p['draft'] for p in data['positions']}
            else:
                value=Reply()(label,raw)['value']
            return dict(meta=dict(model=model,ok=True,error=None,finish='stop',prompt=80,completion=20),value=value)
        return job(submit)

    def test_exactly_one_additional_prose_pass(self):
        arm.execute(self.items,self.cfg,self.lock,True)
        receipt=run.load(self.root/'results.lock')
        self.assertEqual(receipt['order'],self.sent)
        self.assertEqual(len(self.sent),18)
        self.assertEqual(receipt['reserved'],49152)
        self.assertEqual(self.sent[:6],[f'{i}.B2.complete'for i in range(1,7)])
        self.assertEqual(self.sent[6:10],['1.B2.local','1.B2.whole','2.B2.local','2.B2.whole'])
        with patch.object(run,'serve',side_effect=AssertionError('live replay')):
            arm.execute(self.items,self.cfg,self.lock,False)
            with self.assertRaises(ValueError):
                arm.execute(self.items,self.cfg,self.lock,True)
        row=run.load(self.root/'outputs/1.json')
        self.assertEqual(row['candidates']['B0'],self.items[0][2])
        self.assertTrue(row['candidates']['B2']['events'][0]['replayed'])
        self.assertEqual(len(row['candidates']['B2']['events']),4)
        (self.root/'calls/3.B2.complete.request').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            arm.execute(self.items,self.cfg,self.lock,False)

    def test_failures_and_budget(self):
        self.fail={'2.B2.complete','4.B2.local','6.B2.whole'}
        arm.execute(self.items,self.cfg,self.lock,True)
        self.assertEqual(len(self.sent),15)
        for i in [2,4,6]:
            d=run.load(self.root/f'outputs/{i}.json')
            v=d['candidates']['B2']
            self.assertEqual(v['delivered'],d['original'])
            self.assertTrue(v['outcome']['fallback'])
        self.assertNotIn('2.B2.local',self.sent)
        self.assertNotIn('4.B2.whole',self.sent)
        arm.execute(self.items,self.cfg,self.lock,False)

    def test_cannot_generate_or_change_a_first_draft(self):
        ledger=arm.Additional(self.root/'calls',self.lock)
        with self.assertRaises(ValueError):
            ledger.apply('1.B2.write',self.items[0][3],self.stub)
        self.items[0][2]['outcome']['candidate'][0]['text']='edited original'
        with self.assertRaises(ValueError):
            arm.complete(self.items,self.lock,self.stub)
        self.assertFalse(self.sent)

    def test_safe_public_completion_envelope(self):
        from scripts.p5m_settings import parse
        content=json.dumps({'sentence1':'The effect is uncertain.'})
        obj,meta=parse(dict(model=run.QWEN,choices=[dict(finish_reason='stop',message=dict(role='assistant',content=content))],
                      usage=dict(prompt_tokens=300,completion_tokens=17)), 'qwen_off')
        self.assertTrue(meta['ok'])
        self.assertEqual(json.loads(content),obj)
