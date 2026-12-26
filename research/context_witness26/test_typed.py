import unittest
from copy import deepcopy

from research.context_witness26.test_secondary import example
from research.context_witness26.test_context import A, B
from research.context_witness26 import typed, review


class Typed(unittest.TestCase):
    def setUp(self):
        self.s, self.w = example()
        self.orig = review.request(self.s, self.w, 2)
        self.sent = typed.request(self.s, self.w, 2)
        self.roles = dict(observation=A+'#a2', attribution=A+'#a0', registration=B+'#a1',
                          enrollment=B+'#a0', analyzed_population=A+'#a2')
        self.reply = dict(self.roles, case=self.sent[1]['case'], identity='match', field='match',
                          population='match', sentence_phrase='baseline index of 47% or less',
                          method_phrase='baseline index ≤47%')

    def check(self, **kw):
        r = dict(self.reply, **kw)
        d = typed.validate(self.s, self.w, 2, self.sent, r)
        self.assertEqual(d['admission'], 'not_run')
        return d

    def test_isolation(self):
        self.assertEqual(self.orig[:2], self.sent[:2])
        copy = deepcopy(self.sent[2])
        for field, address in self.roles.items():
            self.assertEqual(copy['properties'][field]['enum'], [address, 'unknown'])
            copy['properties'][field] = self.orig[2]['properties'][field]
        self.assertEqual(copy, self.orig[2])
        self.assertNotEqual(self.sent, self.orig)
        self.assertEqual(self.check(), review.validate(self.s, self.w, 2, self.orig, self.reply))
        self.assertEqual(self.check()['status'], 'review_recorded')

    def test_no_filling(self):
        for field in self.roles:
            for pointer in [*self.sent[1]['excerpts'], 'unknown', None]:
                if pointer != self.roles[field]:
                    self.assertEqual(self.check(**{field: pointer})['status'], 'abstain')

    def test_fields_and_phrases(self):
        for field in ['field', 'identity', 'population']:
            for tag in ('conflict', 'unknown'):
                self.assertEqual(self.check(**{field: tag})['status'], 'abstain')
        for field in ('sentence_phrase', 'method_phrase'):
            self.assertEqual(self.check(**{field: '47%'})['status'], 'abstain')

    def test_drift_and_inapplicability(self):
        self.assertEqual(typed.validate(self.s, self.w, 2, self.orig, self.reply)['status'], 'abstain')
        self.sent[2]['properties']['observation']['enum'].remove('unknown')
        self.assertEqual(self.check()['status'], 'abstain')
        self.assertIsNone(typed.request(*example(linked=False), 2))
        self.assertIsNone(typed.request(*example(note='Two trials contributed.'), 2))
