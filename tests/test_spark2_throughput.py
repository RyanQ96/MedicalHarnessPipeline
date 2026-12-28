import asyncio
import unittest
from copy import deepcopy

from spark2 import pipeline as pp, prompts as P, throughput as t


class Scripted:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    async def chat(self, messages, **kw):
        self.calls.append((kw['tag'], messages, kw))
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return deepcopy(item)


def vote(**kwargs):
    return dict(dict.fromkeys(t.AXES, 'pass'), **kwargs)


class TestThroughput(unittest.TestCase):
    def setUp(self):
        self.cards = {'P1.F1': dict(id='P1.F1', paper_key='p', study={'label': 'cohort'},
                                    evidence=['S1'], context=['S2'], title='Study')}
        self.pk = {'p': dict(title='Study', authors=['Example X'], year=2022, units=[
            {'id': 'S1', 'text': 'Recovery was 51% with A versus 39% with B.'},
            {'id': 'S2', 'text': 'Adults were studied.'},
            {'id': 'S3', 'text': 'An unrelated endpoint was measured.'}])}
        self.sent = {'text': 'Recovery was 51% with A versus 39% with B.', 'cards': ['P1.F1']}

    def check(self, *outputs, copies=1):
        self.llm = Scripted(*outputs)
        return asyncio.run(t.verify_batch(self.llm, 'q', {}, [self.sent] * copies, self.cards, self.pk))

    def test_independent_opt_in(self):
        self.assertIsNone(pp.Pipeline(None, None, None).fast)
        cfg = {'bound_throughput': True}
        fast = pp.Pipeline(None, None, None, cfg)
        self.assertIs(fast.fast, t)
        self.assertEqual(fast.cfg['n_read'], 30)
        self.assertTrue(fast.cfg['followup'])
        self.assertIn('effect', P.READ_SCHEMA['properties']['findings']['items']['required'])
        self.assertIn('entities', P.PLAN_SCHEMA['required'])
        self.assertIn('entity_expansions', t.PLAN['required'])
        self.assertIn('comparator', t.READ['properties']['study']['required'])
        self.assertEqual(t.READ['properties']['findings']['items']['required'], ['evidence', 'claim', 'context', 'facets'])
        for key in ['verify', 'followup', 'identity_guard', 'anchors']:
            with self.assertRaises(ValueError):
                pp.Pipeline(None, None, None, {**cfg, key: False})

    def test_verification_payload(self):
        v, keep = self.check(vote(), copies=2)
        self.assertEqual(len(keep), 2)
        self.assertEqual(len(self.llm.calls), 1)
        tag, msgs, kw = self.llm.calls[0]
        self.assertEqual(tag, 'verify')
        self.assertEqual(kw['retries'], 1)
        self.assertNotIn('unrelated', msgs[1]['content'])
        self.assertIn('Adults', msgs[1]['content'])
        self.assertNotIn('verify_action', self.sent)

    def test_unclear_and_error_never_pass(self):
        for v in [vote(scope='unclear'), vote(identity='fail'), vote(arms='fail'), {'arms': 'pass'},
                  vote(arms='unknown'), RuntimeError('offline')]:
            _, out = self.check(v, {'revised': ''})
            self.assertFalse(out)

    def test_repair_requires_new_check(self):
        old = self.sent['text']
        self.sent['text'] = 'At 24 weeks, ' + old
        bad = vote(outcome='fail')
        for new, n in [(vote(), 1), (bad, 0), (ValueError('malformed'), 0)]:
            _, out = self.check(bad, {'revised': old}, new)
            self.assertEqual([x[0] for x in self.llm.calls], ['verify', 'repair', 'verify'])
            self.assertEqual(len(out), n)

    def test_no_resurrection(self):
        for text in (self.sent['text'], 'Recovery was 73% with A versus 39% with B.'):
            _, out = self.check(vote(scope='fail'), {'revised': text}, vote())
            self.assertEqual(out, [])
            self.assertEqual(len(self.llm.calls), 2)

    def test_numbers_veto(self):
        self.sent['text'] = 'Recovery was 73% with A versus 39% with B.'
        _, out = self.check(vote(), {'revised': ''})
        self.assertFalse(out)

    def test_unlinked_source_rejected(self):
        self.cards['P1.F1']['context'] = ['S8']
        with self.assertRaises(ValueError):
            self.check(vote())
