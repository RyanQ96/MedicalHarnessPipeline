"""Synthetic fixtures only. Run with python -IB tests/test_proof_timing.py."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import proof_timing as timing  # noqa: E402


def call(start, end, model='q', stage='study_map'):
    return timing.Call('synthetic', 1, stage, model, 9, 80, start, end, end - start)


class Intervals(unittest.TestCase):
    def test_nested_cross_model_and_touching(self):
        calls = [call(0, 10), call(1, 3), call(2, 6, 'v', 'check'), call(10, 11), call(13, 15)]
        data = timing.analyze(calls, {'first_start_unix': 0, 'wall_s': 16}, [1])
        obs = data['observed']
        self.assertEqual(obs['overall']['depth_s'], {0: 2, 1: 8, 2: 4, 3: 1})
        self.assertEqual(obs['overall']['union_s'], 13)
        self.assertEqual(obs['overall']['multi_s'], 5)
        self.assertEqual(obs['overall']['excess_s'], 6)
        self.assertEqual(obs['cross_model_excess_s'], 4)
        self.assertEqual(obs['models']['v']['exclusive_s'], 0)
        self.assertEqual(obs['wall_outside_calls_s'], 3)
        self.assertEqual(data['timeline'][1]['added_union_s'], 0)
        self.assertEqual(data['same_model_overlap_proxy']['q']['overtakes'], 1)
        self.assertEqual(data['same_model_overlap_proxy']['q']['arrived_behind'], 1)
        self.assertIn('skipped', data['hypothetical_study_map'])

    def test_two_waves_break_even_and_regression(self):
        calls = [call(0, 4), call(1, 8), call(2, 12), call(12, 15, 'v', 'check'),
                 call(15, 17), call(16, 19)]
        rows, _ = timing.proxies(calls, 0)
        sim = timing.experiment(rows, 20, [1, 2])
        self.assertEqual(sim['one_lane_reconstruction_s'], [12, 4])
        self.assertEqual(sim['two_lane_no_faster_jobs_floor_s'], 8)
        # Release staggering and the wave boundary prevent a 2x speedup.
        self.assertEqual(sim['scenarios'][0]['map_s'], 11)
        self.assertEqual(sim['scenarios'][0]['wall_s'], 15)
        self.assertLess(sim['scenarios'][1]['saved_s'], 0)

    def test_rolling_release_slack(self):
        rows, _ = timing.proxies([call(0, 4), call(1, 8), call(2, 12), call(5, 16)], 0)
        self.assertEqual(timing.replay(rows, 1, 1), 16)
        self.assertEqual(timing.replay(rows, 2, 1), 9)
        self.assertEqual(timing.replay(rows, 2, 1.5), 13)
        self.assertEqual(sum(r['prior_overlap_s'] for r in rows), 7 + 6 + 3)

    def test_skip_non_fifo_or_window_overflow(self):
        for calls in ([call(0, 3), call(1, 2)], [call(i, i + 5) for i in range(4)]):
            rows, _ = timing.proxies(calls, 0)
            self.assertIn('skipped', timing.experiment(rows, 10, [1]))

    def test_resume_requires_disjoint_suffix(self):
        writer = call(10, 12, stage='full_writer_local')
        self.assertIsNone(timing.writer_suffix([call(0, 11), writer], 14))
        self.assertIsNone(timing.writer_suffix([writer, call(13, 14)], 14))
        self.assertEqual(timing.writer_suffix([call(1, 9), writer], 14)['hypothetical_wall_s'], 5)


class Audit(unittest.TestCase):
    def setUp(self):
        out = ROOT / 'data/local/timing'
        out.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=out)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.checked = self.root / 'checked.json'
        self.events = [dict(stage=stage, usage=dict(model=m, prompt=p, completion=10, seconds=2))
                       for stage, m, p in [('later', 'q', 2), ('first', 'q', 1),
                                           ('full_writer_local', 'v', 1)]]
        for i in (1, 2):
            begin = dict(start=i, model='q', ordinal=i, index=i)
            self.put(f'upstream/starts/{i:05d}.json', begin)
            self.put(f'upstream/{i:05d}.json', dict(begin, elapsed=2, prompt=i, completion=10,
                                                   status=200, finish='stop'))
        self.put('writer-0.meter', dict(time=5, seconds=2, prompt=1, completion=10,
                                        status=200, finish='stop'))

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(data).encode()
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def fixture(self):
        sha = self.put('run/traces/S.json', {'events': [dict(e, seconds=2) for e in self.events],
                                              'unrelated': 'synthetic-secret'})
        common = dict(qid='S', trace_sha=sha, seconds=8)
        self.put('report.json', dict(common, stages={e['stage']: 1 for e in self.events},
                                     trace_seconds=7, posts=3, by_model={'q': 2, 'v': 1},
                                     non_200=0, usage_unknown=0, finish={'stop': 3},
                                     prompt=4, completion=30, writer_attempts=1))
        self.put('checked.json', dict(common, request_count=3, finishes={'stop': 3}, event_errors={},
                                      single_question_incl_services=12, boot_seconds={}, token_totals={
                                          'q': dict(n=2, prompt=3, completion=20),
                                          'v': dict(n=1, prompt=1, completion=10)}))
        return sha

    def test_join_out_of_order_and_model_less_meter(self):
        calls, meta = timing.load(self.root, self.checked, self.fixture())
        self.assertEqual([c.event for c in calls], [2, 1, 3])
        self.assertEqual(calls[-1].model, 'v')
        audit = timing.analyze(calls, meta, [1])
        self.assertNotIn('synthetic-secret', json.dumps(audit))
        self.assertEqual(audit['timeline'][-1]['start'], 4)

    def test_reject_colliding_usage(self):
        self.events[0]['usage']['prompt'] = 1
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            timing.load(self.root, self.checked, self.fixture())

    def test_reject_bad_digest_unpaired_and_mismatched_starts(self):
        sha = self.fixture()
        with self.assertRaisesRegex(ValueError, 'digest'):
            timing.load(self.root, self.checked, 'not-the-digest')
        name = 'upstream/starts/00001.json'
        self.put(name, dict(start=99, model='q', ordinal=1, index=1))
        with self.assertRaisesRegex(ValueError, 'start mismatch'):
            timing.load(self.root, self.checked, sha)
        (self.root / name).unlink()
        with self.assertRaisesRegex(ValueError, 'unpaired'):
            timing.load(self.root, self.checked, sha)

    def test_reject_token_mismatch_or_missing_meter(self):
        sha = self.fixture()
        checked = timing.read(self.checked)
        checked['token_totals']['q']['completion'] += 1
        self.put(self.checked.name, checked)
        with self.assertRaisesRegex(ValueError, 'token'):
            timing.load(self.root, self.checked, sha)
        (self.root / 'writer-0.meter').unlink()
        with self.assertRaisesRegex(ValueError, 'meter'):
            timing.load(self.root, self.checked, sha)


if __name__ == '__main__':
    unittest.main()
