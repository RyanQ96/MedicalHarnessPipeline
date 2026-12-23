"""Pure synthetic fixtures. Never read a report, launch a process or connect a socket."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from experiments.outcome_map import dev_a as run, dev_a_inputs as src
from medharness import export, full_writer
from tests.test_outcome_writer import DRAFT, LINK, NORTH, SOUTH, checkpoint, receipt


def load(path):
    return json.loads(path.read_bytes())


class SourceChain(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=run.RUNS)))
        self.enterContext(patch.object(src, 'P1', self.root))
        self.folder = self.root / 'items/1'
        calls = self.folder / 'calls'
        calls.mkdir(parents=True)
        self.request = calls / '1.shared.write.request'
        self.response = calls / '1.shared.write.json'
        request, response = receipt(checkpoint())
        self.request.write_bytes(request)
        self.response.write_bytes(response)
        self.entry = dict(request=src.digest(request), response=src.digest(response), prompt=75,
                          completion=50, error=None)
        self.label = '1.shared.write'
        self.gen = self.folder / 'generation.lock'
        self.item = self.folder / 'item.lock'
        self.seal_pair(self.entry)

    def seal_pair(self, generation):
        self.gen.write_bytes(run.encode({self.label: generation}))
        record = dict(version='P1', generation=src.digest(self.gen.read_bytes()), calls={self.label: self.entry})
        self.results = dict(plan='test', records={'1': record})
        self.item.write_bytes((run.protocol.line(dict(plan='test', record=record)) + '\n').encode())

    def test_reject_changed_locks_and_swapped_valid_draft(self):
        self.assertEqual(src.shared_write(1, self.results)[0], receipt(checkpoint()))
        for f in (self.item, self.gen, self.request, self.response):
            raw = f.read_bytes()
            f.write_bytes(raw + b' ')
            with self.assertRaises(ValueError):
                src.shared_write(1, self.results)
            f.write_bytes(raw)
        other = load(self.response)
        other['value']['sentences'].reverse()
        self.response.write_bytes(run.encode(other))
        with self.assertRaises(ValueError):
            src.shared_write(1, self.results)
        self.seal_pair(dict(self.entry, response=src.digest(self.response.read_bytes())))
        with self.assertRaisesRegex(ValueError, 'inconsistent'):
            src.shared_write(1, self.results)

    def test_wrong_root_digest_and_indirection(self):
        (self.root / 'results.lock').write_bytes(run.encode(self.results))
        with self.assertRaisesRegex(ValueError, 'digest'):
            src.load()
        other = self.request.rename(self.request.with_name('alternate'))
        self.request.symlink_to(other)
        with self.assertRaisesRegex(ValueError, 'indirect'):
            src.shared_write(1, self.results)


class Runner(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory(dir=run.RUNS)))
        self.enterContext(patch.object(run, 'RUNS', self.root))
        self.host = self.enterContext(patch.object(run, 'uname'))
        self.host.return_value.nodename = 'devvm24554.rva0.facebook.com'
        self.http = self.enterContext(patch.object(full_writer, 'HTTPConnection', side_effect=AssertionError('network')))
        self.transport = full_writer._local
        self.items = []
        for i in range(1, 7):
            s = checkpoint()
            s.question += f' Case {i}.'
            self.items.append(src.Item(i, s, receipt(s), dict(test=i), ('test', 'offline', 'record_id')))
        self.enterContext(patch.object(src, 'load', return_value=(self.items, {'synthetic': True})))
        self.fake = self.enterContext(patch.object(full_writer, '_local', side_effect=self.reply))
        self.permits = []
        self.change = {}
        self.name = 'outcome-devA-test'
        self.out = self.root / self.name
        self.sha, self.plan = run.preflight()

    def authorize(self, info):
        self.permits.append(info)
        return True

    def reply(self, cfg, role, raw, *, raw_content, transport_meta):
        info = self.permits[-1]
        tag = info['tag']
        self.assertTrue((self.out / f"{info['job']}.{tag}.start").exists())
        self.assertEqual(info['request'], src.digest(raw))
        self.assertEqual(raw_content, tag == 'rewrite')
        self.assertEqual(role, 'write' if tag in ('rewrite', 'complete') else tag)
        self.assertEqual(next(iter(cfg.values()))['base_url'], 'http://127.0.0.1:' + str(info['port']))
        self.assertNotIn(b'NEVER_FORWARD', raw)
        if tag == 'rewrite':
            case = dict(map=[LINK]) if info['job'].endswith('.map') else {}
            value = json.dumps(dict(case, **DRAFT))
            value = '[' + value + ']'
        elif tag == 'complete':
            value = dict(sentence1=NORTH, sentence2=SOUTH)
        elif tag == 'local':
            value = dict(sentences=[dict(index=k, supported=True, defect='PRIVATE') for k in (2, 1)])
        else:
            value = dict(reject=[], residual_safe=True, defect='PRIVATE')
        result = dict(value=value, prompt=100, completion=20, finish='stop', reasoning_content='PRIVATE')
        change = self.change.get(info['ordinal'], {})
        if isinstance(change, BaseException):
            raise change
        result.update(change)
        return result

    def execute(self):
        return run.execute(self.name, expected_plan=self.sha, authorize=self.authorize)

    def test_closed_and_all_inputs_checked_before_dispatch(self):
        self.assertEqual(len(self.plan['jobs']), 12)
        for name, plan, guard in [(self.name, self.sha, None), ('../escape', self.sha, self.authorize),
                                  (self.name, 'wrong', self.authorize)]:
            with self.assertRaises(ValueError):
                run.execute(name, expected_plan=plan, authorize=guard)
        self.items[-1].state.question += 'drift'
        with self.assertRaises(RuntimeError):
            self.execute()
        self.fake.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_all_arms_real_projection_and_export_no_private_content(self):
        before = deepcopy(self.items)
        result = self.execute()
        self.assertEqual(self.items, before)
        self.assertEqual(result, src.digest((self.out / 'results.lock').read_bytes()))
        lock = load(self.out / 'results.lock')
        self.assertEqual(len(lock['records']), 12)
        self.assertEqual(self.fake.call_count, 48)
        self.assertEqual([p['tag'] for p in self.permits], list(run.STEPS) * 12)
        self.assertEqual([p['job'] for p in self.permits[::4]], [f'{i}.{a}' for i in range(1, 7)
                         for a in (('direct', 'map') if i % 2 else ('map', 'direct'))])
        self.assertEqual([p['port'] for p in self.permits], [32331, 32331, 32332, 32332] * 12)
        self.assertEqual(lock['totals'], dict(posts=48, reserved=122880, prompt=4800, completion=960,
                                              unknown_usage=0, seconds=lock['totals']['seconds']))
        for key, sha in lock['records'].items():
            f = self.out / (key + '.json')
            self.assertEqual(sha, src.digest(f.read_bytes()))
            record = load(f)
            self.assertEqual(record['outcome'], 'admitted')
            self.assertEqual(record['candidate'], record['filtered'])
            self.assertEqual(record['candidate'], record['admitted'])
            self.assertEqual(record['export']['sentences'][0]['sentence1']['text'], NORTH)
            case, = record['calls'][0]['public']
            self.assertEqual(list(case), ['map', 'sentences'] if key.endswith('.map') else ['sentences'])
            self.assertEqual(list(case['sentences'][0]), ['uses', 'text'])
        for f in self.out.iterdir():
            self.assertEqual(f.stat().st_mode & 0o077, 0)
            self.assertNotIn(b'PRIVATE', f.read_bytes())
            self.assertNotIn(b'NEVER_FORWARD', f.read_bytes())
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(self.fake.call_count, 48)

    def test_semantic_reject_is_a_labeled_original_not_a_filtered_export(self):
        self.change[4] = dict(value=dict(reject=[1], residual_safe=True, defect='PRIVATE'))
        self.execute()
        record = load(self.out / '1.direct.json')
        self.assertEqual(record['outcome'], 'fallback')
        self.assertEqual(len(record['candidate']), 2)
        self.assertEqual(record['filtered'], record['candidate'][1:])
        self.assertEqual(record['admitted'], [])
        self.assertEqual(record['export'], export.render(self.items[0].state, *self.items[0].rendering))
        self.assertEqual(load(self.out / '1.map.json')['outcome'], 'admitted')

    def test_wrong_host_never_dispatches(self):
        self.host.return_value.nodename = 'different'
        with self.assertRaisesRegex(ValueError, 'host'):
            self.execute()
        self.fake.assert_not_called()

    def test_invalid_whole_indices_stop_even_on_explicit_veto(self):
        self.change[4] = dict(value=dict(reject=[77], residual_safe=False, defect='PRIVATE'))
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.fake.call_count, 4)
        record = load(self.out / '1.direct.json')
        self.assertEqual(record['outcome'], 'failed')
        for call in record['calls']:
            meter = self.out / f"1.direct.{call['tag']}.meter"
            self.assertEqual(src.digest(meter.read_bytes()), call['meter'])
            self.assertNotIn('public', load(meter))

    def test_permission_revoked_between_posts(self):
        def guard(info):
            return self.authorize(info) if info['ordinal'] < 3 else False
        with self.assertRaises(RuntimeError):
            run.execute(self.name, expected_plan=self.sha, authorize=guard)
        self.assertEqual(self.fake.call_count, 2)
        self.assertEqual(load(self.out / 'failure.lock')['totals']['reserved'], 4096)
        self.assertFalse((self.out / 'results.lock').exists())

    def test_lost_response_consumes_budget_stops_and_cannot_resume(self):
        self.change[3] = TimeoutError('PRIVATE')
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.fake.call_count, 3)
        totals = load(self.out / 'failure.lock')['totals']
        self.assertEqual((totals['posts'], totals['reserved'], totals['unknown_usage']), (3, 7168, 1))
        self.assertFalse((self.out / 'results.lock').exists())
        self.assertEqual(load(self.out / '1.direct.json')['outcome'], 'failed')
        meter = load(self.out / '1.direct.local.meter')
        self.assertEqual(meter['category'], 'timeout')
        self.assertNotIn('http_status', meter)
        self.assertTrue(all(b'PRIVATE' not in f.read_bytes() for f in self.out.iterdir()))
        with self.assertRaises(FileExistsError):
            self.execute()
        self.assertEqual(self.fake.call_count, 3)

    def test_http_failure_retains_only_code_and_category_no_body_or_retry(self):
        self.fake.side_effect = self.transport
        self.http.side_effect = None  # still a Mock; no socket
        response = self.http.return_value.getresponse.return_value
        response.status = 422
        response.reason = 'PRIVATE'
        response.read.side_effect = AssertionError('must not read error body')
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.plan['version'], 'devA-outcome-2')
        self.assertEqual(self.fake.call_count, 1)
        response.read.assert_not_called()
        meter = load(self.out / '1.direct.rewrite.meter')
        record = load(self.out / '1.direct.json')
        for item in (meter, record['calls'][0]):
            self.assertEqual((item['http_status'], item['category']), (422, 'http_error'))
            self.assertNotIn('public', item)
        self.assertEqual(load(self.out / 'failure.lock')['totals']['unknown_usage'], 1)
        self.assertTrue(all(b'PRIVATE' not in f.read_bytes() for f in self.out.iterdir()))

    def test_invalid_rewrite_does_not_persist_response_or_advance(self):
        self.change[1] = dict(value='[{"reasoning":"PRIVATE"}]')
        with self.assertRaises(RuntimeError):
            self.execute()
        self.assertEqual(self.fake.call_count, 1)
        self.assertTrue(all(b'PRIVATE' not in f.read_bytes() for f in self.out.iterdir()))

    def test_budget_enforced_before_authorization(self):
        with patch.object(run, 'MAX_TOKENS', 2048):
            self.sha, _ = run.preflight()
            with self.assertRaises(RuntimeError):
                self.execute()
        self.assertEqual(len(self.permits), 1)
        self.assertEqual(self.fake.call_count, 1)
