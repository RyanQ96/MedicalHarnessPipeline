"""Offline integration tests: convert a verified copy of sealed proof-b, never run its code."""

import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).absolute().parents[1]
OLD = HERE.parent / 'e2e-24554/data/proof-b'
LOCAL = HERE / 'data/local'
Q = 'W12_EXT_01'
TRACE = f'run/traces/{Q}.json'
OUT = 'run/answers.jsonl'
MANIFEST = 'run/manifest.json'
SEAL = 'settled.lock'
spec = importlib.util.spec_from_file_location('accept_settled', HERE / 'scripts/accept_settled.py')
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


def load(path):
    return json.loads(path.read_bytes())


def put(path, obj):
    data = (json.dumps(obj, sort_keys=True, ensure_ascii=False) + '\n').encode()
    path.write_bytes(data)
    return a.sha(data)


def fixture(dst):
    # Copy data, not links, launcher, service logs, permissions or old locks.
    report = load(OLD / 'report.json')
    for name, expected in {
        'report.json': '7c0469068272865f1a5a7f98b62c810e2b7805c3539e3d2fb213b87a0c56022a',
        MANIFEST: '6fb2da081f9f392e987a8aaf759f44997b9cdaeb048e1c2a752fdaeaeba9f821',
        'question.jsonl': 'bc67aba8bc5c93f8906e095b3053d06968031adb64073e5cc8072a19d30b80cb',
        TRACE: report['trace_sha'], OUT: report['answer_sha'],
    }.items():
        if a.sha(a.regular(OLD / name)) != expected:
            raise ValueError('changed A1 fixture source: ' + name)
    for name in ('question.jsonl', TRACE, OUT, 'run/plans.jsonl', 'run/errors.jsonl'):
        (dst / name).parent.mkdir(parents=True, exist_ok=True)
        (dst / name).write_bytes(a.regular(OLD / name))
    for folder, ext in [('', 'json'), ('starts', 'json'), ('receipts', 'json'), ('requests', 'request')]:
        (dst / 'upstream' / folder).mkdir(parents=True, exist_ok=True)
        for i in range(1, report['posts'] - report['writer_attempts'] + 1):
            name = Path('upstream') / folder / f'{i:05}.{ext}'
            (dst / name).write_bytes(a.regular(OLD / name))
    mf = load(OLD / MANIFEST)
    mf['config']['scope_synthesis']['guard_challenged_fills'] = True
    mf['git']['commit'] = a.COMMIT
    mf['config_path'] = mf['questions'] = 'DO-NOT-OPEN'
    put(dst / MANIFEST, mf)
    t = load(dst / TRACE)
    events = t['events']
    pool = next(e for e in events if e['stage'] == 'scope_pool')
    merge = next(e for e in events if e['stage'] == 'scope_merge')
    # A1 predates capture and Guard. Synthesize those fields, not a measured guard result.
    before = events[:events.index(pool) + 1]
    prefix = put(dst / 'pre-merge.json', dict(events=len(before), pool=pool['eligible'], view='G',
                 nodes=list(pool['candidates']), done=t['done'], evidence=t['evidence'],
                 answer=next(e['answer'] for e in reversed(before) if 'answer' in e)))
    merge['withheld_fills'] = []
    calls = []
    for i, step in enumerate(('write', 'complete', 'local', 'whole')):
        old = load(OLD / f'writer-{i}.meter')
        m = dict(step=step, at=old['time'], request=old['request'], reserved=2048 if i < 2 else 3072,
                 model=events[-5+i]['usage']['model'])
        m['start'] = put(dst / f'{i}.start', m)
        m.update({k: old[k] for k in ('prompt', 'completion', 'status', 'finish', 'seconds')})
        m['receipt'] = put(dst / f'{i}.meter', m)
        calls.append(m)
    put(dst / SEAL, dict(qid=Q, prefix=prefix, trace=put(dst / TRACE, t), export=report['answer_sha'],
        elapsed=report['seconds'], posts=report['posts'], writer=calls, errors={},
        usage={k: report[k] for k in ('prompt', 'completion')}, scope_fallback=merge['fallback'],
        selected=merge['selected'], withheld=[], writer_fallback=False, reason='delivered',
        sentences=report['sentences'], refs=report['refs']))


class TestSettled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for path in (HERE / 'data', LOCAL):
            path.mkdir(exist_ok=True)
            a.directory(path)
        cls.tmp = tempfile.TemporaryDirectory(dir=LOCAL, prefix='acceptance-test-')
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.source = Path(cls.tmp.name) / 'simulated-a1'
        fixture(cls.source)

    def setUp(self):
        self.d = self.source.parent / 'case'
        shutil.copytree(self.source, self.d)
        self.addCleanup(shutil.rmtree, self.d)

    def read(self, **kwargs):
        # The real CLI must never recognize A1 as a member of the fresh five.
        return a.inspect(self.d, allowed=(Q,), **kwargs)

    def mutate(self, name, **fields):
        obj = load(self.d / name)
        obj.update(fields)
        return put(self.d / name, obj)

    def reseal(self, t, **changes):
        self.mutate(SEAL, trace=put(self.d / TRACE, t), **changes)

    def fallback(self, n, empty=False):
        t, lock = load(self.d / TRACE), load(self.d / SEAL)
        es = t['events']
        answer = [] if empty else t['answer']
        t['answer'] = answer
        merge = next(e for e in es if e['stage'] == 'scope_merge')
        merge.update(answer=answer, fallback=True)
        for i in range(n, 4):
            for ext in ('start', 'meter'):
                (self.d / f'{i}.{ext}').unlink()
        del es[-5+n:-1]
        es[-1] = dict(stage='full_writer', original=answer, attempts=n, fallback=True,
                      usage=None, seconds=0, reason='no_admission', admitted=[])
        uses = [e['usage'] for e in es if e['usage'] is not None]
        totals = {k: sum(u[k] for u in uses) for k in ('prompt', 'completion')}
        t['cost'] = dict(llm_calls=len(uses), prompt_tokens=totals['prompt'],
                         completion_tokens=totals['completion'], seconds=round(sum(e['seconds'] for e in es), 2),
                         llm_seconds=round(sum(u['seconds'] for u in uses), 2))
        if empty:
            lock['export'] = self.mutate(OUT, response_str='', references=[], sentences=[])
            lock.update(sentences=0, refs=0)
            self.mutate(MANIFEST, audit=dict(questions=1))
        lock.update(posts=len(uses), usage=totals, reason='no_admission', writer_fallback=True,
                    scope_fallback=True, writer=lock['writer'][:n], trace=put(self.d / TRACE, t))
        put(self.d / SEAL, lock)

    def test_sealed_a1_cost_and_answer(self):
        before = {p: p.stat().st_mtime_ns for p in self.d.rglob('*')}
        result = self.read(expected_lock=a.sha((self.d / SEAL).read_bytes()))
        self.assertEqual(result['review'], [])
        self.assertEqual(result['writer']['outcome'], 'delivered_changed')
        self.assertFalse(result['scope']['guard_triggered'])
        self.assertEqual(result['export'], load(OLD / OUT))
        self.assertEqual(result['cost']['usage'], dict(prompt=124889, completion=18227))
        self.assertEqual(result['cost']['posts'], 116)
        self.assertEqual(result['cost']['by_model'][a.GPT]['posts'], 39)
        self.assertEqual(result['cost']['latency_seconds'], 1900.048)
        self.assertIsNone(result['cost']['usd'])
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.d.rglob('*')})

    def test_unsettled_cli_no_other_reads(self):
        (self.d / SEAL).unlink()
        stream = io.StringIO()
        with patch.object(sys, 'argv', ['accept', str(self.d)]), contextlib.redirect_stdout(stream), \
                patch.object(a, 'regular', wraps=a.regular) as read:
            self.assertEqual(a.main(), 2)
            read.assert_called_once_with(self.d / SEAL)
        self.assertIn('settled.lock', json.loads(stream.getvalue())['error'])

    def test_a1_not_accepted_by_default(self):
        with self.assertRaisesRegex(ValueError, 'qid'):
            a.inspect(self.d)

    def test_external_digest(self):
        for field in ('expected_question', 'expected_lock'):
            with self.assertRaisesRegex(ValueError, 'external'):
                self.read(**{field: '0' * 64})

    def test_prefix_hash(self):
        self.mutate('pre-merge.json', nodes=[])
        with self.assertRaisesRegex(ValueError, 'prefix SHA'):
            self.read()

    def test_boundary_even_after_reseal(self):
        self.mutate(SEAL, prefix=self.mutate('pre-merge.json', events=1))
        with self.assertRaisesRegex(ValueError, 'boundary'):
            self.read()

    def test_symlink_rejected(self):
        req = self.d / 'upstream/requests/00001.request'
        req.unlink()
        req.symlink_to(self.d / 'question.jsonl')
        with self.assertRaisesRegex(ValueError, 'regular file'):
            self.read()

    def test_request_tamper(self):
        self.mutate('upstream/requests/00001.request', messages=[])
        with self.assertRaisesRegex(ValueError, 'start/request'):
            self.read()

    def test_start_tamper(self):
        self.mutate('upstream/starts/00002.json', port=1)
        with self.assertRaisesRegex(ValueError, 'start/request'):
            self.read()

    def test_unmatched_receipt(self):
        self.mutate('upstream/receipts/00001.json', completion=1)
        with self.assertRaisesRegex(ValueError, 'receipt mismatch'):
            self.read()

    def test_missing_request(self):
        (self.d / 'upstream/requests/00003.request').unlink()
        with self.assertRaisesRegex(ValueError, 'inventory'):
            self.read()

    def test_unknown_usage(self):
        self.mutate('upstream/00003.json', prompt=None)
        with self.assertRaisesRegex(ValueError, 'invalid prompt'):
            self.read()

    def test_stage_usage_wrong_same_total(self):
        t = load(self.d / TRACE)
        u = [e['usage'] for e in t['events'] if e['usage']]
        u[1]['prompt'] += 1
        u[2]['prompt'] -= 1
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'multiset'):
            self.read()

    def test_stage_error_is_not_silent(self):
        t = load(self.d / TRACE)
        t['events'][2]['error'] = 'simulated'
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'error summary'):
            self.read()
        self.reseal(t, errors={'select': 1})
        self.assertEqual(self.read()['status'], 'review')

    def test_plan_replay(self):
        t = load(self.d / TRACE)
        t['events'][0]['replay'] = True
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'replay'):
            self.read()

    def test_guard_present_and_unknown(self):
        t = load(self.d / TRACE)
        merge = next(e for e in t['events'] if e['stage'] == 'scope_merge')
        merge['withheld_fills'] = ['C1']
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'scope summary'):
            self.read()
        self.reseal(t, withheld=['C1'])
        self.assertTrue(self.read()['scope']['guard_triggered'])
        del merge['withheld_fills']
        self.reseal(t, withheld=[])
        self.assertIsNone(self.read()['scope']['guard_triggered'])

    def test_receipt_hash(self):
        self.mutate('0.meter', seconds=1)
        with self.assertRaisesRegex(ValueError, 'settled receipt'):
            self.read()

    def test_orphan_writer(self):
        (self.d / '4.start').touch()
        with self.assertRaisesRegex(ValueError, 'writer inventory'):
            self.read()

    def test_writer_admitted_indices(self):
        t = load(self.d / TRACE)
        t['events'][-1]['final_indices'] = [1, 2]
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'admitted'):
            self.read()

    def test_fallback_prefixes(self):
        for n in reversed(range(5)):
            with self.subTest(n=n):
                if n != 4:
                    shutil.rmtree(self.d)
                    shutil.copytree(self.source, self.d)
                self.fallback(n)
                report = self.read()
                self.assertEqual(report['writer']['outcome'], 'fallback_original')
                self.assertEqual(report['cost']['posts'], 112+n)
                self.assertEqual(report['status'], 'consistent')

    def test_empty_fallback(self):
        self.fallback(0, empty=True)
        result = self.read()
        self.assertEqual(result['status'], 'review')
        self.assertFalse(result['nonempty'])
        self.assertEqual(result['writer']['outcome'], 'fallback_empty')

    def test_fake_fallback(self):
        t = load(self.d / TRACE)
        t['events'][-1].update(fallback=True, reason='no_admission')
        self.reseal(t, writer_fallback=True, reason='no_admission')
        with self.assertRaisesRegex(ValueError, 'restore original'):
            self.read()

    def test_export_even_after_reseal(self):
        row = load(self.d / OUT)
        row['references'][0]['ref_excerpt'] += ' invented'
        self.mutate(SEAL, export=put(self.d / OUT, row))
        with self.assertRaisesRegex(ValueError, 'reconstruction'):
            self.read()

    def test_quote_even_after_reseal(self):
        t = load(self.d / TRACE)
        t['spans'][t['answer'][0]['spans'][0]]['text'] = 'invented'
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'non-verbatim'):
            self.read()

    def test_fulltext_must_match_specific_passage(self):
        t = load(self.d / TRACE)
        sid = next(s for s, sp in t['spans'].items() if sp['view'] == 'fulltext')
        t['answer'] = [dict(text='Example.', spans=[sid])]
        cfg = load(self.d / MANIFEST)['config']
        self.assertEqual(a.rebuild(t, cfg)[1], {'fulltext': 1})
        sp = t['spans'][sid]
        t['docs'][sp['key']]['passages'][sid.split('.s')[0]]['text'] = 'changed'
        with self.assertRaisesRegex(ValueError, 'non-verbatim'):
            a.rebuild(t, cfg)

    def test_wrong_cost_with_valid_trace_hash(self):
        t = load(self.d / TRACE)
        t['cost']['prompt_tokens'] += 1
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'usage totals'):
            self.read()

    def test_latency_not_sum_of_parallel_calls(self):
        cost = self.read()['cost']
        self.assertGreater(cost['trace_cost']['llm_seconds'], cost['latency_seconds'])
        self.assertLess(cost['request_envelope_seconds'], cost['latency_seconds'])
        self.mutate(SEAL, elapsed=1)
        with self.assertRaisesRegex(ValueError, 'latency'):
            self.read()

    def test_unsupported_transport(self):
        for name in ('upstream/00003.json', 'upstream/receipts/00003.json'):
            self.mutate(name, finish='length')
        with self.assertRaisesRegex(ValueError, 'transport'):
            self.read()

    def test_fatal(self):
        put(self.d / 'upstream/fatal.json', {})
        with self.assertRaisesRegex(ValueError, 'fatal'):
            self.read()

    def test_writer_request_binding(self):
        t = load(self.d / TRACE)
        t['events'][-2]['request_sha256'] = '0' * 64
        self.reseal(t)
        with self.assertRaisesRegex(ValueError, 'start/request'):
            self.read()

    def test_reconsider_rewrite_not_forced_to_stop(self):
        t = load(self.d / TRACE)
        next(e for e in t['events'] if e['stage'] == 'scope_merge')['answer'] = []
        next(e for e in t['events'] if e['stage'] == 'reconsider_action')['action'] = 'REWRITE'
        self.reseal(t)
        self.assertEqual(self.read()['scope']['reconsider_actions'], ['REWRITE'])

    def test_elided_optional_stage_review(self):
        t = load(self.d / TRACE)
        t['events'] = [e for e in t['events'] if e['stage'] != 'reconsider_action']
        self.reseal(t)
        self.assertEqual(self.read()['status'], 'review')

    def test_nonfinite_and_duplicate(self):
        for raw in ('{"a": 1, "a": 1}', '{"elapsed": NaN}', '{"elapsed": 1e999}'):
            with self.assertRaises(ValueError):
                a.parse(raw)


if __name__ == '__main__':
    unittest.main()
