"""Hermetic paired replay. The supervisor and HTTP layer are unreachable in this suite."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from medharness import export
from scripts import writer_delivery_run as run
from test_writer_delivery import Reply, state_fixture


class StagedExecution(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = run.load_config('configs/w15_recheck.toml')
        self.items = []
        for i in range(1, 7):
            s = state_fixture()
            s.qid = f'X{i}'
            self.items.append((s, run.render(s, self.cfg)))
        self.sent = []
        self.failures = set()
        for guard in [patch.object(run, 'OUT', self.root), patch.object(run, 'PAPER', self.root),
                      patch.object(run, 'HTTPConnection', side_effect=AssertionError('unexpected network')),
                      patch.object(run.supervisor, 'serving', side_effect=AssertionError('GPU forbidden in tests')),
                      patch.object(run, 'serve', self.stub)]:
            guard.start()
            self.addCleanup(guard.stop)
        (self.root/'execution.sha256').write_text('test')

    def stub(self, model, stage, call):
        def submit(label, raw, body):
            self.assertEqual(body['model'], model)
            self.assertEqual(stage==1, label.endswith('.write'))
            self.sent.append(label)
            if label in self.failures:
                return dict(meta=dict(model=model,ok=False,error='truncated',prompt=60,completion=2048),value=None)
            reply=Reply()(label, raw)
            value=reply.pop('value')
            return dict(meta=dict(model=model,ok=True,error=None,**reply),value=value)
        return call(submit)

    def start(self):
        run.seal(self.root/'plan.json', run.stamp('synthetic',self.items))
        before = deepcopy(self.items)
        run.execute(self.items, self.cfg, True)
        self.assertEqual(self.items, before)
        lock=run.load(self.root/'results.lock')
        self.assertEqual(lock['order'], self.sent)
        with patch.object(run,'serve',side_effect=AssertionError('replay made a live call')):
            run.execute(self.items,self.cfg,False)
        return lock

    def test_all_stages_and_no_relaunch(self):
        lock=self.start()
        self.assertEqual(len(lock['calls']), 36)
        self.assertEqual(lock['reserved'], 98304)
        self.assertEqual(self.sent[:4], ['1.B0.write','1.B1.write','2.B1.write','2.B0.write'])
        self.assertEqual(self.sent[12:18], ['1.B1.local','1.B1.whole','1.B0.local','1.B0.whole',
                                           '2.B0.local','2.B0.whole'])
        with self.assertRaises(ValueError):
            run.execute(self.items,self.cfg,True)
        self.assertEqual(len(self.sent),36)

    def test_preserve_failed_upstream_and_bad_replies(self):
        self.failures={'2.B1.write','3.B0.local','5.B1.whole'}
        self.items[0]=(None,export.empty_row('X1','Compare outcomes.','T','S'))
        c=self.items[3][0]
        c.answer=c.answer[1:2]
        self.items[3]=(c,run.render(c,self.cfg))
        self.start()
        self.assertEqual(len(self.sent),21)
        for i,arm in [(1,'B0'),(1,'B1'),(2,'B1'),(3,'B0'),(4,'B1'),(4,'B0'),(5,'B1')]:
            row=run.load(self.root/f'outputs/{i}.json')['candidates'][arm]
            self.assertEqual(row['delivered'],self.items[i-1][1])
            self.assertTrue(row['outcome']['fallback'])
            self.assertEqual(row['outcome']['admitted'],[])
        self.assertNotIn('2.B1.local', self.sent)
        self.assertNotIn('3.B0.whole', self.sent)

    def test_tampering_never_becomes_a_fallback(self):
        self.start()
        path=self.root/'calls/1.B0.whole.request'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            run.execute(self.items,self.cfg,False)

    def test_rehydrate_the_exact_cli_rows_and_reject_drift(self):
        folder = self.root/'upstream'
        src = folder/'original'
        run.seal(src/'closed.json', {})
        run.seal(src/'cli_done.json', {})
        cfg = deepcopy(self.cfg)
        cfg['llm']['base_url'] = 'http://127.0.0.1:32571'
        cfg['verifier']['base_url'] = 'http://127.0.0.1:32572'
        run.seal(src/'run/manifest.json', dict(git={'commit':'ced3a33dd861ec924f530067981a51ee8e7f9906'},
                 plans_from=None, n=6, errors=0, config=cfg))
        run.write(src/'run/errors.jsonl', b'')
        ids = ['X'+str(i) for i in range(1,7)]
        questions = {qid: 'Synthetic question '+qid for qid in ids}
        panel = [{'question_sha256':run.sha256(questions[qid].encode()).hexdigest()} for qid in ids]
        run.seal(self.root/'docs/results/p7/panel.json', {'panel':panel})
        run.seal(self.root/'original.json',dict(cases=[dict(qid=qid) for qid in ids]))
        baseline = []
        for qid in ids:
            state=state_fixture()
            state.qid=qid
            state.question=questions[state.qid]
            state.events=[dict(stage='plan')]
            run.seal(src/f'run/traces/{state.qid}.json',state.to_json())
            baseline.append(run.render(state,cfg))
        run.write(src/'run/answers.jsonl', ''.join(run.line(a)+'\n' for a in baseline).encode())
        files = {str(f.relative_to(src)):run.digest(f) for f in src.rglob('*') if f.is_file()}
        run.seal(folder/'original.lock',files)
        digest=run.digest(folder/'original.lock')
        with patch.object(run,'ROOT',self.root), patch.object(run,'load_config',return_value=deepcopy(self.cfg)):
            restored, actual_cfg=run.fixed_inputs(folder,digest)
        self.assertEqual(actual_cfg,cfg)
        self.assertEqual([a for _,a in restored],baseline)
        (src/'run/answers.jsonl').write_bytes(b'')
        with self.assertRaises(ValueError):
            run.fixed_inputs(folder,digest)
        self.assertFalse(self.sent)

    def test_bad_source_never_sends(self):
        state=self.items[0][0]
        state.docs['202']['pmcid']='wrong'
        with self.assertRaises(ValueError):
            run.writers(state)
        self.assertFalse(self.sent)
