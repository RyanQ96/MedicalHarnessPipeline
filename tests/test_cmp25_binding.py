"""CMP25: test the original four-call Writer through export, without services."""
from copy import deepcopy
import unittest

from tests import test_relation_completion as original


class IdempotentAddress(unittest.TestCase):
    run_case = original.Completion.run_case

    def setUp(self):
        self.state, _ = original.fixture()
        self.simple = [dict(uses=[f'U{i}'], text=self.state.answer[i-1]['text'])
                       for i in (1, 3, 5, 1, 3, 5)]
        self.twice = deepcopy(self.simple)
        for n in (1, 2, 4):
            self.twice[n-1]['uses'] *= 2

    def evaluate(self, draft, **kw):
        return self.run_case(deepcopy(self.state), draft, **kw)

    def test_duplicate_equals_one_whole_path_not_two_witnesses(self):
        saved = deepcopy(self.twice)
        calls, log, row = self.evaluate(self.twice)
        ref, one, other = self.evaluate(self.simple)
        self.assertEqual(self.twice, saved)
        self.assertEqual(log['collapsed_uses_positions'], [1, 2, 4])
        self.assertNotIn('collapsed_uses_positions', one)
        self.assertEqual(list(calls), ['write', 'complete', 'local', 'whole'])
        self.assertEqual(calls, ref)
        self.assertEqual(row, other)
        self.assertFalse(log['fallback'])
        self.assertEqual(log['first_draft'], one['first_draft'])
        self.assertEqual(len(log['first_draft']), 6)
        self.assertEqual(log['first_draft'][0]['spans'], self.state.answer[0]['spans'])
        self.assertEqual(len(row['sentences'][0]['sentence1']['supported_citations']),1)

    def test_vetoes_still_apply(self):
        _, log, _ = self.evaluate(self.twice, refuse=[1], reject=[2])
        self.assertEqual(log['final_indices'], [3,4,5,6])
        self.assertTrue(self.evaluate(self.twice, unsafe=True)[1]['fallback'])
        self.assertTrue(self.evaluate(self.twice, fail='local')[1]['fallback'])

    def test_invalid_or_unbound_never_fixed(self):
        for ids in ([], ['U1']*3, ['U999']*2, ['U3','U999']):
            draft=deepcopy(self.simple);draft[0]['uses']=ids
            calls, log, _=self.evaluate(draft)
            self.assertTrue(log['fallback']);self.assertEqual(list(calls),['write'])
        self.assertEqual(self.evaluate(self.twice,opts={'relation_completion':False})[1]['reason'],'binding_failure')

    def test_distinct_paths_same_article_and_cross_report(self):
        for second in ('U2','U3'):
            draft=deepcopy(self.simple);draft[0]['uses']=['U1',second]
            calls,log,_=self.evaluate(draft)
            self.assertNotIn('collapsed_uses_positions',log)
            self.assertEqual(log['uses'][0],draft[0]['uses'])
            self.assertEqual(len(calls),4)

    def test_summary_still_requires_existing_positive_vote(self):
        state, draft = original.fixture()
        draft[0]['uses'] *= 2
        def veto(value):value.update(decision='keep', witnesses=[])
        _,log,_=self.run_case(state,draft,change=veto)
        self.assertEqual(log['relation_completion']['added'],[])
        self.assertEqual(log['first_draft'][0]['spans'],log['admitted'][0]['spans'])
