import unittest
from scripts.p5s_verify import (admit, global_keep, inputs, issues, local_keep, project, render,
                                delta, numbers)


class Admission(unittest.TestCase):
    def test_binding(self):
        for row in inputs():
            flat, aliases = project(row)
            rev = {v: k for k, v in aliases.items()}
            answer = [dict(text=x['text'], source_ids=[rev[s] for s in x['spans']]) for x in row['answer']]
            self.assertEqual(render(row, answer, aliases)['sentence_support'], row['answer'])
            self.assertEqual(render(row, [], aliases)['rendered']['references'], [])
            self.assertIsNone(render(row, [dict(text='X.', source_ids=['S999'])], aliases))

    def test_flags(self):
        src = {'S1': dict(view='abstract', title='Study', text='Risk was 2.0%.', year=2002)}
        def flags(text, ids):
            return issues(dict(text=text, source_ids=ids), src)
        self.assertEqual(flags('Risk was 2%.', ['S1']), [])
        self.assertIn('unlocated_number', flags('Risk was 20%.', ['S1']))
        self.assertIn('multiple_sentences', flags('One. Two.', ['S1']))
        self.assertIn('illegal_id', flags('A.', ['C1']))
        self.assertIn('out_of_bounds', flags('A.', ['S2']))
        self.assertIn('repeated_id', flags('A.', ['S1', 'S1']))
        self.assertIn('no_ids', flags('A.', []))
        self.assertEqual(numbers('HR 1.20 [0.30, 1.40]'), {'1.2', '0.3', '1.4'})

    def test_percentage_and_separator_preflight(self):
        self.assertEqual(numbers('87·7%'), numbers('87.7%'))
        self.assertFalse(numbers('87%') <= numbers('87·7%'))
        self.assertEqual(numbers('1,2'), {'1', '2'})
        self.assertEqual(numbers('1,234,567.80'), {'1234567.8'})
        self.assertNotIn('12', numbers('1,2'))
        src = {'S1': dict(view='abstract', title='Study', text='Risk was 87·7%.', year=2002)}
        self.assertEqual(issues(dict(text='Risk was 87.7%.', source_ids=['S1']), src), [])
        self.assertIn('unlocated_number', issues(dict(text='Risk was 87%.', source_ids=['S1']), src))
        self.assertEqual(src['S1']['text'], 'Risk was 87·7%.')

    def test_dependence(self):
        row = inputs()[0]
        flat, aliases = project(row)
        sources = flat['sources']
        sid = next(i for i, s in sources.items() if s['view'] != 'title')
        draft = [dict(text=t, source_ids=[sid]) for t in ('A result.', 'It matters.')]
        def mock(mode, folder, stage, system, data, schema):
            if stage == 'local':
                self.assertEqual([x['index'] for x in data['cases']], [2, 1])
                return dict(sentences=[dict(index=1, supported=False), dict(index=2, supported=True)])
            self.assertEqual([x['index'] for x in data['answer']], [2])
            return dict(reject=[], residual_safe=False)
        result = admit(row, aliases, sources, draft, None, mock)
        self.assertEqual(result['post'], [])
        self.assertEqual(result['kept'], [2])
        self.assertEqual(result['change']['links'], dict(added=0, removed=2))
        self.assertEqual(delta(draft, draft)['sentences']['removed'], 0)
        self.assertEqual(global_keep([2], dict(reject=[1], residual_safe=True))[0], [])
        self.assertEqual(local_keep([dict(index=1)], None)[0], [])
