"""Run in an isolated interpreter, in this directory, with no repo environment."""
from pathlib import Path
import hashlib
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from report import compute, report


class DailyTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).with_name('2026-12-24.json')
        self.data = json.loads(self.path.read_bytes())
        self.c = self.data['arms']['C']['rows']

    def test_frozen(self):
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).hexdigest(),
                         '945a5579e016ae0dc639fffb574315bf991fe43e14f176ef29368b2f6adea4b2')
        self.assertEqual(self.path.with_suffix('.md').read_text(), report(self.data))

    def test_independent_f1_before_mean(self):
        # S3: 3 of 5 matched, 2 of 4 grounded; 2 of 5 matched, 4 of 4 grounded.
        result = compute(self.data)
        self.assertAlmostEqual(result['full']['S']['f1'], (6 / 11 + 4 / 7) / 8)
        self.assertAlmostEqual(result['full']['S']['recall'], 19 / 32)
        self.assertAlmostEqual(result['full']['F']['recall'], 10 / 32)
        self.assertAlmostEqual(result['full']['F']['f1'], 1 / 8)
        self.assertNotAlmostEqual(result['by_case']['S']['A3']['f1'], 2 * .5 * .75 / 1.25)

    def test_missing_is_not_zero(self):
        result = compute(self.data)
        self.assertIsNone(result['full']['C'])
        self.assertEqual(result['common'], ['A1', 'A3', 'A4'])
        self.assertAlmostEqual(result['subset']['C']['f1'], 11 / 90)
        self.assertEqual(result['by_case']['C']['A4']['f1'], 0)
        self.assertNotIn('A2', result['by_case']['C'])

    def test_imputed_read(self):
        self.c[1]['reads'] = self.c[0]['reads']
        self.assertRaises(ValueError, compute, self.data)

    def test_single_reader(self):
        self.c[0]['reads'].pop()
        self.assertRaises(ValueError, compute, self.data)

    def test_target_drift(self):
        self.c[-1]['reads'][1]['fn'] = 1
        self.assertRaises(ValueError, compute, self.data)

    def test_agreement_requires_feasible_intersection(self):
        self.c[2]['agreement'] = 4
        self.assertRaises(ValueError, compute, self.data)

    def test_duplicate_changed_observation(self):
        self.c[2]['answer'] = self.data['arms']['S']['rows'][2]['answer']
        self.assertRaises(ValueError, compute, self.data)

    def test_preserve_failed_cleanup(self):
        self.data['batches'][1]['status'] = 'ok'
        self.assertRaises(ValueError, compute, self.data)

    def test_batch_overlap(self):
        self.data['batches'][1]['slots'].append('A1')
        self.assertRaises(ValueError, compute, self.data)

    def test_shifted_cases(self):
        self.c.reverse()
        self.assertRaises(ValueError, compute, self.data)

    def test_upper_bound_known_cost(self):
        self.c[1]['unknown'] = 8
        self.assertRaises(ValueError, compute, self.data)


if __name__ == '__main__':
    unittest.main()
