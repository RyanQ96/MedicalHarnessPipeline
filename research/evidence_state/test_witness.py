"""Standalone grammar tests: invented texts only, no model replies."""
import unittest

from witness import NO, OPEN, YES, act, probe, review, unique


def one(q, text, *ctx):
    lines = dict(enumerate([text, *ctx]))
    w, = probe(q, q, lines)
    for k, a, b in w.spans:
        assert 0 <= a < b <= len(lines[k])
    return w


class TestWitness(unittest.TestCase):
    def test_role_swap(self):
        line = 'Pressure fell by 2 units.'
        self.assertEqual(one('Did pressure increase?', line).state, YES)
        self.assertEqual(one('What was the increase in pressure?', line).state, NO)
        self.assertEqual(one('Did pressure increase?', 'It did not increase.').state, OPEN)
        self.assertEqual(one('Did pressure increase?', 'HR 0.8 (0.3 to 2.2).').state, OPEN)
        self.assertEqual(one('Did they measure pain? Report the increase.', line).state, NO)

    def test_ci_is_not_default(self):
        text = 'Ratio 1.2; 92% CI 0.9 to 1.6.'
        self.assertEqual(one('Give the confidence level.', text).state, YES)
        self.assertEqual(one('Give the 99% CI.', text).state, NO)
        self.assertEqual(one('Give the confidence level.', 'Rate 92%.').state, OPEN)
        self.assertEqual(one('Report the confidence level.', text + ' Other: 99% CI 1 to 2.').state, OPEN)

    def test_assignment_not_bag_of_words(self):
        q = 'At week 7 with 3 mg?'
        self.assertEqual(one(q, '3 mg at week 7; 5 mg at week 8.').state, YES)
        self.assertEqual(one(q, '5 mg at week 7; 3 mg at week 8.').state, NO)
        self.assertEqual(one(q, 'Arm A at week 7; arm B at week 8.', 'Doses: 3 mg and 5 mg.').state, OPEN)
        self.assertEqual(one('At week 7?', 'No timing given.', 'Week 7 was planned.').state, OPEN)

    def test_quote_offsets(self):
        text = 'Week 4: -0.4 (SE 0.1). Week 8: -0.4 (SE 0.2).'
        for start in [text.find('-0.4'), text.rfind('-0.4')]:
            self.assertFalse(unique(dict(source='s', start=start, end=start+4, quote='-0.4'), {'s': text}))
        self.assertTrue(unique(dict(source='s', start=0, end=len(text), quote=text), {'s': text}))
        self.assertFalse(unique(dict(source='s', start=1, end=len(text), quote=text), {'s': text}))

    def test_absence_and_actions(self):
        self.assertEqual(review('At week 7?', {'s': 'Week 8.'}, None)['state'], OPEN)
        rows = [dict(requirement='99% CI', ids=['v'])]
        source = {'v': ('s', 'Ratio 1.2; 92% CI 0.9 to 1.6.')}
        self.assertEqual(act('What confidence level?', rows, source)[:2], ('observed', 'final'))
        self.assertEqual(act('What confidence level?', rows, source, literal=True)[:2], ('reopen_1', 'final'))
        self.assertEqual(act('What confidence level?', rows, {'v': ('s', 'Ratio 1.2.')})[:2], ('reopen_1', 'reread'))


if __name__ == '__main__':
    unittest.main()
