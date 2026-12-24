"""CPU-only tests: no model/guard imports, socket creation, subprocess or GPU calls."""
import contextlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import probe as p


def stream(text=None, finish='stop', prompt=560):
    def frame(choices, **usage):
        return b'data: ' + json.dumps(dict(choices=choices, usage=usage)).encode()

    text = text or json.dumps({'digits': [0, 1, 2, 3] * 16})
    return [b': heartbeat', frame([dict(index=0, delta={'role': 'assistant'})]),
            frame([dict(index=0, delta={})], completion_tokens=1),
            frame([dict(index=0, delta={'content': text[:10]})], completion_tokens=2),
            frame([dict(index=0, delta={'content': text[10:]}, finish_reason=finish)]),
            frame([], prompt_tokens=prompt, completion_tokens=135), b'data: [DONE]']


class TestProbe(unittest.TestCase):
    def test_default_no_effect(self):
        with patch.object(p, 'run') as run, patch.object(p, 'load_guard') as guard, \
                patch.object(p.http.client, 'HTTPConnection') as http, \
                contextlib.redirect_stdout(io.StringIO()) as output, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(p.main([]), 0)
            result = json.loads(output.getvalue())
            self.assertFalse(result['execute'])
            self.assertEqual(len(result['arms']), 8)
            for args in (['--execute-one'], ['--execute-one', '--role', 'gpt', '--cap', '2'],
                         ['--execute-one', '--role', 'gpt', '--cap', '2', '--confirm-exclusive', '00-cleared-gpt-4'],
                         ['--cap', '32'], ['--exec']):
                with self.assertRaises(SystemExit):
                    p.main(args)
            run.assert_not_called()
            guard.assert_not_called()
            http.assert_not_called()

    def test_ladder(self):
        for c in p.LEVELS:
            self.assertEqual(p.delta('qwen', c).get('--max-mamba-cache-size', '8'), str(max(8, 5*c)))
            self.assertNotIn('--max-mamba-cache-size', p.delta('gpt', c))
            for lanes in p.workload(c):
                self.assertLessEqual(p.bound(lanes), 32768)
                self.assertEqual(p.COUNT % len(lanes), 0)
        self.assertEqual(p.plan('gpt', 2)['min_free_MiB'], 12698)
        with self.assertRaises(p.Stop):
            p.bound(['long'] * 4)
        with self.assertRaises(p.Stop):
            p.configure(['--max-running-requests', '1'], 'gpt', 2)

    def test_prompts(self):
        for role in p.ARGV_SHA:
            for shape in p.SHAPES:
                a = p.body(role, 'synthetic', shape, 0)
                b = json.loads(a)
                self.assertNotEqual(a, p.body(role, 'synthetic', shape, 1))
                self.assertEqual(a, p.body(role, 'synthetic', shape, 0))
                self.assertEqual(b['response_format']['type'], 'json_schema')
                self.assertTrue(b['stream_options']['continuous_usage_stats'])
                if role == 'gpt':
                    self.assertEqual(b['reasoning_effort'], 'low')
                else:
                    self.assertFalse(b['chat_template_kwargs']['enable_thinking'])

    def test_public_content_only(self):
        row = p.parse_sse(stream(), 0, 'short', iter(range(1, 8)).__next__)
        self.assertEqual((row['ttft_s'], row['visible_s'], row['latency_s']), (3, 4, 7))
        self.assertTrue(row['exact'])
        self.assertNotIn('digits', json.dumps(row))
        self.assertNotIn('private', p.code(ValueError('private')))

    def test_opaque_frame_skipped_before_decode(self):
        data = stream()
        data[2] = b'data: {"reasoning_content":"<opaque>","usage":{"completion_tokens":1}}'
        with patch.object(p.json, 'loads', wraps=json.loads) as decode:
            row = p.parse_sse(data, 0, 'short', iter(range(1, 8)).__next__)
            self.assertEqual(row['ttft_s'], 3)
            self.assertFalse(any('<opaque>' in str(call) for call in decode.call_args_list))

    def test_failures(self):
        for data in (stream(finish='length'), stream(finish='abort'), stream(prompt=32000),
                     stream('{}'), stream('{'), stream('{"digits":[],"digits":[]}'),
                     stream(json.dumps({'digits': [True]*64})), stream()[:-1],
                     stream()[:-2] + stream()[-1:], [b'data: {"error":1}']):
            with self.assertRaises(p.Stop):
                p.parse_sse(data, 0, 'short', lambda: 1)

    def test_summary(self):
        rows = [dict(latency_s=i, ttft_s=1, visible_s=2, exact=True, prompt=500, completion=130)
                for i in range(1, 21)] + [dict(error='non_stop')]
        out = p.summary(rows, 10)
        self.assertEqual(out['latency_s']['p95'], 19)
        self.assertEqual((out['valid_rps'], out['completion_tps'], out['attempted']), (2, 260, 21))

    def test_numeric_child_signals(self):
        obs = p.Observer()
        obs.line(b'max_total_num_tokens=33792, chunked_prefill_size=2048, max_prefill_tokens=16384, max_running_requests=2, context_len=32768,')
        obs.line(b'Decode batch [123], #running-req: 2,')
        self.assertEqual(obs.resolved, [33792, 2048, 2, 32768])
        self.assertEqual(obs.decode[0][1], 2)
        obs.line(b'KV cache pool is full. Retract requests.')
        with self.assertRaisesRegex(p.Stop, 'kv_retract'):
            obs.check()
        obs.line(b'torch.OutOfMemoryError')
        with self.assertRaisesRegex(p.Stop, 'oom'):
            obs.check()

    def test_stage(self):
        fake = types.SimpleNamespace(tag='qwen', model='synthetic', validate=lambda: None)
        obs = p.Observer()
        rows = []

        def send(*_):
            obs.line(b'Decode batch, #running-req: 2,')
            return p.parse_sse(stream(), 0, 'short', lambda: 1)

        p.stage(fake, obs, ['short', 'short'], 4, 100, rows, send)
        self.assertTrue(rows[0]['observed_full_width'])
        self.assertEqual(rows[0]['valid'], 4)
        with self.assertRaisesRegex(p.Stop, 'failed_requests'):
            p.stage(fake, obs, ['short'], 4, 100, rows, lambda *_: 1 / 0)
        self.assertEqual(rows[-1]['attempted'], 1)
        self.assertEqual(rows[-1]['errors'], {'ZeroDivisionError': 1})

    def test_one_boot_sweep_and_clamp(self):
        obs = p.Observer()
        obs.resolved = [p.TOKENS, 2048, 4, 32768]
        starts = []
        server = types.SimpleNamespace(start=lambda: starts.append(1) or {'seconds': 2})
        report = dict(warm=[], steady=[])

        def fake_stage(server, obs, lanes, count, seed, dest):
            dest.append(dict(lanes=lanes, valid_rps=len(lanes), observed_full_width=True, seed=seed))

        with patch.object(p, 'stage', side_effect=fake_stage), patch.object(obs, 'sample'):
            p.experiment(None, server, obs, p.plan('qwen', 4), report)
            self.assertEqual(starts, [1])
            self.assertEqual([len(r['lanes']) for r in report['steady']], [1,1,1,2,2,2,4,4,4])
            self.assertEqual(report['steady'][6]['rps_vs_width_1'], 4)
            self.assertNotIn('rps_vs_width_1', report['steady'][-1])
            self.assertEqual(len(set(r['seed'] for r in report['steady'])), 9)
            obs.resolved[2] = 1
            with self.assertRaisesRegex(p.Stop, 'resolved_capacity'):
                p.experiment(None, server, obs, p.plan('qwen', 4), report)
            self.assertEqual(len(report['steady']), 9)

    def test_cleanup_on_failure(self):
        events = []
        receipts = []

        class Fake:
            def __init__(self, i):
                self.uid, self.args, self.p = 'fake', [], None

            def lock(self, stack):
                stack.callback(events.append, 'release')

            def close(self):
                events.append('close')

            def guard_lock(self):
                events.append('lock_check')

        guard = types.SimpleNamespace(Server=Fake, checkweights=lambda: events.append('weights'),
                                     idle=lambda i: 'fake', seal=lambda _, obj: receipts.append(obj))
        with patch.object(p, 'load_guard', return_value=guard), \
                patch.object(p, 'configure', return_value=[]), \
                patch.object(p.tempfile, 'mkdtemp', return_value='/nonexistent'), \
                patch.object(p, 'experiment', side_effect=p.Stop('oom')), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(p.run(p.plan('gpt', 2)), 1)
        self.assertEqual(events, ['close', 'weights', 'lock_check', 'release'])
        self.assertFalse(receipts[0]['passed'])
        self.assertEqual(receipts[0]['failure'], 'oom')


if __name__ == '__main__':
    unittest.main()
