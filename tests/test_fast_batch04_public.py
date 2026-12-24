"""Offline archive regressions. Generated questions/index and in-memory transport only."""
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from threading import Barrier, Lock
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from test_fast_batch04_core import FakeFast, fixture_cfg, make_index
from scripts.batch04.dispatch import Fault, PublicArchive, Ticket, encode
from scripts.batch04.metrics import frozen_prefix, public_calls, replay
from scripts.batch04.runner import execute, limits


class EmptyScreen(FakeFast):
    """Reproduce the *shape* of the 33-call abstention batch, not the actual data."""
    def __init__(self, n=6, mode='qwen', fault='empty'):
        super().__init__(mode)
        self.ready = Barrier(3 if n == 6 else n, timeout=5)
        self.raw, self.public, self.fault = {}, {}, fault
        self.mutex = Lock()

    def __call__(self, t, raw):
        reply = super().__call__(t, raw)
        with self.mutex:
            self.raw[t.key] = raw
        packet = json.loads(reply.payload)
        # These are not public scientific outputs and must not appear anywhere.
        packet.update(headers={'Authorization': 'SECRET-HEADER'}, credentials='SECRET-AUTH',
                      reasoning_content='SECRET-ENV', debug='SECRET-ENVELOPE')
        message = packet['choices'][0]['message']
        if t.model.startswith('openai/'):
            message['reasoning_content'] = 'SECRET-HIDDEN'
        if self.fault == 'empty':
            if t.qid == 'Fiction1' and t.tag == 'fast_read':
                message['content'] = encode(dict(observations=[], search=[]))
            elif t.tag == 'fast_whole':
                message['content'] = encode(dict(reject=[1], residual_safe=t.qid in ('Fiction0', 'Fiction2', 'Fiction3'),
                                                  defect='synthetic negative judgment'))
        if t.qid == 'Fiction0' and t.tag == 'fast_whole':
            if self.fault == 'timeout':
                raise TimeoutError('SECRET-TRANSPORT')
            if self.fault == 'unknown_usage':
                del packet['usage']
            if self.fault == 'wrong_ticket':
                reply = replace(reply, ticket=replace(t, qid='Fiction1'))
            if self.fault == 'private':
                message['content'] = encode(dict(reasoning='SECRET-COT', text='<think>SECRET-TEXT</think>'))
            if self.fault == 'bad_json':
                message['content'] = '{SECRET-INCOMPLETE'
        message['content'] = ' ' + message['content'] + '\n'
        with self.mutex:
            self.public[t.key] = message['content'].encode()
        return replace(reply, payload=encode(packet).encode())


class PublicTests(unittest.TestCase):
    def setUp(self):
        folder = ROOT / 'data/local/timing'
        folder.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=folder)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pairs = [(f'Fiction{i}', f'Fiction{i}') for i in range(6)]
        make_index(self.root / 'ix', self.pairs)

    def batch(self, fault='empty', n=6, mode='qwen'):
        out = self.root / fault
        cfg = fixture_cfg(self.root / 'ix', mode)
        backend = EmptyScreen(n, mode, fault)
        result = execute(cfg, self.pairs[:n], out, limits(workers=n, qwen=min(n, 4)), backend)
        self.assertEqual(result, replay(out))
        for directory in (out, out / 'public', out / 'traces'):
            for f in directory.iterdir():
                if f.is_file():
                    self.assertNotIn(b'SECRET-', f.read_bytes(), f.name)
        return out, backend, result

    def test_six_abstentions_33_calls_and_complete_state(self):
        out, backend, result = self.batch()
        self.assertEqual((result['valid'], result['failed'], result['amortized_s']), (0, 6, None))
        self.assertFalse(result['clean'])
        self.assertEqual(len(backend.calls), 33)
        meta = json.loads((out / 'batch.json').read_bytes())
        self.assertEqual(set(meta['digests']), {'requests.jsonl', 'answers.jsonl', 'questions.jsonl', 'errors.jsonl'})
        self.assertTrue(meta['public']['complete'], meta['public'])
        self.assertEqual(meta['public']['tickets'], 33)
        self.assertEqual(meta['public']['index_sha256'], sha256((out / 'public/index.json').read_bytes()).hexdigest())
        empty = [json.loads(line) for line in (out / 'answers.jsonl').read_text().splitlines()]
        self.assertEqual(len(empty), 6)
        self.assertTrue(all(not e['sentences'] and not e['references'] for e in empty))
        expected = ['whole_empty', 'no_observations', 'whole_empty', 'whole_empty', 'unsafe_residual', 'unsafe_residual']
        errors = [json.loads(line)['error'] for line in (out / 'errors.jsonl').read_text().splitlines()]
        self.assertEqual(errors, ['fast_' + e for e in expected])
        for (qid, _), status in zip(self.pairs, expected, strict=True):
            trace = json.loads((out / 'traces' / f'{qid}.json').read_bytes())
            last = trace['events'][-1]
            self.assertEqual((trace['qid'], last['stage'], last['status']), (qid, 'fast_summary', status))
            self.assertTrue(last['empty'])
            self.assertIn('cards', last)
            self.assertTrue(any(e['stage'] == 'fast_window' and e['visible'] for e in trace['events']))
            if status != 'no_observations':
                self.assertTrue(any(e['stage'] == 'fast_static' and 'flags' in e for e in trace['events']))
            events = {e['usage']['ticket']: e for e in trace['events'] if e.get('usage')}
            rows = public_calls(out, qid)
            self.assertEqual(len(rows), 3 if status == 'no_observations' else 6)
            self.assertEqual(len(rows), len(events))
            for r in rows:
                key = r['ticket']
                self.assertTrue(r['replayable'])
                self.assertEqual(r['raw'], backend.raw[key])
                self.assertEqual(r['value'], events[key]['result'])
                self.assertEqual(r['request_sha256'], events[key]['attempt']['request_sha256'])
                self.assertEqual((out / 'public' / f"{r['index']:05d}.json").read_bytes(), backend.public[key])
            if status == 'no_observations':
                with self.assertRaisesRegex(Fault, 'incomplete_prefix'):
                    frozen_prefix(out, qid)
            else:
                replay_draft = frozen_prefix(out, qid)
                for r in rows[:4]:
                    self.assertEqual(replay_draft(r['tag'][5:], r['raw'])['value'], r['value'])
                with self.assertRaisesRegex(Fault, 'prefix_mismatch'):
                    replay_draft('local', rows[4]['raw'])
        with self.assertRaisesRegex(Fault, 'prefix_mismatch'):
            frozen_prefix(out, 'Fiction0')('plan', public_calls(out, 'Fiction1')[0]['raw'])

        # Reconstruct an actual withheld decision using only public responses.
        # Then fix the *same* draft prefix and change the synthetic suffix alone.
        from scripts.batch04.runner import Harness
        h = Harness(fixture_cfg(self.root / 'ix', 'qwen'))
        replay_all = frozen_prefix(out, 'Fiction0', 'whole')
        state = h.run('Fiction0', 'Fiction0', fast_backend=replay_all)
        self.assertEqual(state.events[-1]['status'], 'whole_empty')
        prefix = frozen_prefix(out, 'Fiction0')
        rows = public_calls(out, 'Fiction0')
        suffix = []

        def counterfactual(stage, raw):
            if stage not in ('local', 'whole'):
                return prefix(stage, raw)
            old = rows[4 + len(suffix)]
            self.assertEqual(raw, old['raw'])
            suffix.append(stage)
            value = old['value'] if stage == 'local' else dict(reject=[], residual_safe=True, defect='')
            return dict(prompt=old['prompt'], completion=old['completion'], finish='stop', value=value)

        state = h.run('Fiction0', 'Fiction0', fast_backend=counterfactual)
        self.assertEqual(suffix, ['local', 'whole'])
        self.assertEqual(state.events[-1]['status'], 'delivered')
        self.assertEqual(replay(out)['valid'], 0)  # no promotion or modification of the original export

    def test_success_gpt_hidden_fields_and_tamper_detection(self):
        out, _, result = self.batch('ok', 2, 'gpt')
        self.assertEqual(result['valid'], 2)
        self.assertTrue(result['clean'])
        rows = public_calls(out, 'Fiction0', batch_sha256=sha256((out / 'batch.json').read_bytes()).hexdigest())
        self.assertTrue(all(r['replayable'] for r in rows))
        with self.assertRaisesRegex(Fault, 'batch_mismatch'):
            public_calls(out, 'Fiction0', batch_sha256='wrong')
        for path in (out / 'public/index.json', out / 'public/00001.request', out / 'public/00001.json',
                     out / 'traces/Fiction0.json'):
            raw = path.read_bytes()
            path.write_bytes(raw + b' ')
            with self.assertRaises(Fault):
                public_calls(out, 'Fiction0')
            path.write_bytes(raw)

    def test_transport_and_unusable_content_never_lose_prior_tickets(self):
        for fault in ('unknown_usage', 'timeout', 'wrong_ticket', 'private', 'bad_json'):
            with self.subTest(fault=fault):
                out, backend, result = self.batch(fault, 1)
                self.assertEqual((len(backend.calls), result['failed']), (6, 1))
                records = public_calls(out, 'Fiction0')
                self.assertTrue(all(r['replayable'] for r in records[:5]))
                self.assertTrue(records[-1]['request_known'])
                self.assertFalse(records[-1]['replayable'])
                self.assertEqual(records[-1]['usage_known'], fault in ('private', 'bad_json'))
                self.assertEqual(records[-1]['value'] is not None, fault == 'unknown_usage')
                self.assertFalse(json.loads((out / 'batch.json').read_bytes())['public']['complete'])
                self.assertGreater(len(json.loads((out / 'traces/Fiction0.json').read_bytes())['events']), 5)
                with self.assertRaisesRegex(Fault, 'incomplete_prefix'):
                    frozen_prefix(out, 'Fiction0', 'whole')

    def test_private_request_and_failed_startup(self):
        archive = PublicArchive(self.root)
        t = Ticket('test', 1, 'x', 1, 'm', 'fast_plan', 'test')
        for body in [dict(messages=[], headers={'api_key': 'SECRET-KEY'}),
                     dict(messages=[dict(role='user', content='Authorization: Bearer SECRET-TOKEN')])]:
            archive.request(t, encode(body).encode(), body)
        self.assertFalse(list(archive.root.iterdir()))
        class NoIndex:
            def __init__(self, cfg):
                raise RuntimeError('SECRET-INIT')
            def run(self, *, fast_backend):
                raise AssertionError('unreachable')
        out = self.root / 'startup'
        result = execute(fixture_cfg(self.root / 'ix', 'qwen'), self.pairs, out, limits(), None, factory=NoIndex)
        self.assertEqual(result['failed'], 6)
        self.assertEqual(json.loads((out / 'batch.json').read_bytes())['public']['unknown_traces'], 6)
        self.assertFalse(json.loads((out / 'traces/Fiction0.json').read_bytes())['state_known'])


if __name__ == '__main__':
    unittest.main()
