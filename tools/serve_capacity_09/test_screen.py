"""Screening-specific CPU-only tests. No tokenizer, model, service or GPU required."""
import contextlib
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screen
from screen import p


class TestScreen(unittest.TestCase):
    def test_default_and_separate_arming(self):
        with patch.object(p, 'run') as run, patch.object(screen, 'token_audit') as tok, \
                contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            screen.main([])
            self.assertFalse(json.loads(out.getvalue())['execute'])
            for args in (['--cap', '8'], ['--execute-screen'], ['--execute-screen', '--cap', '4'],
                         ['--execute-screen', '--cap', '4', '--confirm-exclusive', '00-cleared-qwen-4'],
                         ['--execute-screen', '--audit-tokens', '--cap', '2']):
                with self.assertRaises(SystemExit):
                    screen.main(args)
            tok.assert_not_called()
            run.assert_not_called()

    def test_limits_and_old_ladder(self):
        for cap, count in [(2, 12), (4, 20)]:
            spec = screen.plan(cap)
            self.assertEqual(spec['argv_delta'], p.delta('qwen', cap))
            self.assertEqual(spec['min_free_MiB'], 2048)
            self.assertEqual(sum(n for _, _, n, _ in p.cases(spec)), count)
            for _, lanes, n, _ in p.cases(spec):
                self.assertLessEqual(len(lanes), cap)
                self.assertLessEqual(p.bound(lanes), 32768)
                self.assertEqual(n % len(lanes), 0)
        self.assertEqual(sum(n for _, _, n, _ in p.cases(p.plan('qwen', 4))), 241)

    def test_no_tail_claim(self):
        row = dict(exact=True, prompt=570, completion=130, latency_s=2, ttft_s=.2, visible_s=.3)
        small = p.summary([row]*8, 4)
        self.assertEqual(small['valid_rps'], 2)
        self.assertNotIn('p95', json.dumps(small))
        self.assertIn('p95', p.summary([row]*24, 12)['latency_s'])

    def test_screen_real_batch_required(self):
        for miss in (False, True):
            starts, seen = [], []
            server = types.SimpleNamespace(start=lambda: starts.append(1) or {'seconds': 2})
            obs = p.Observer()
            obs.resolved = [p.TOKENS, 2048, 4, 32768]
            report = dict(warm=[], steady=[])

            def fake_stage(server, obs, lanes, count, seed, dest):
                seen.extend(lanes * (count // len(lanes)))
                dest.append(dict(lanes=lanes, valid_rps=len(lanes),
                                 observed_full_width=not (miss and len(lanes) == 2)))

            check = self.assertRaisesRegex(p.Stop, 'batch_not_observed') if miss else contextlib.nullcontext()
            with patch.object(obs, 'sample'), patch.object(p, 'stage', side_effect=fake_stage), check:
                p.experiment(None, server, obs, screen.plan(4), report)
            self.assertEqual(starts, [1])
            self.assertEqual(len(seen), 9 if miss else 20)
            self.assertEqual(report['steady'], [])
            if not miss:
                self.assertEqual([len(r['lanes']) for r in report['screen']], [1, 2, 2, 4])
                self.assertNotIn('rps_vs_width_1', report['screen'][2])

    def test_low_memory_raises_even_in_screen(self):
        server = types.SimpleNamespace(uid='fake', validate=lambda: None)
        guard = types.SimpleNamespace(cmd=lambda *_: '2047')
        with self.assertRaisesRegex(p.Stop, 'headroom'):
            p.Observer().sample(guard, server, screen.plan(2)['min_free_MiB'])


if __name__ == '__main__':
    unittest.main()
