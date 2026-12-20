import copy
import unittest
from scripts.p5s_writer import project, grouped, patch, inputs, validate, encode, WRITE


class Writer(unittest.TestCase):
    def test_boundary(self):
        for r in inputs():
            flat, aliases = project(r)
            poison = copy.deepcopy(r)
            for k in set(r) - {'question', 'eligible', 'candidates', 'docs', 'spans'}:
                poison[k] = 'SECRET'
            poison['eligible'].reverse()
            poison['spans']['SECRET'] = {'text': 'SECRET'}
            poison['docs']['SECRET'] = {'title': 'SECRET'}
            poison['candidates']['SECRET'] = {'text': 'SECRET'}
            self.assertEqual(project(poison), (flat, aliases))
            self.assertNotIn(b'SECRET', encode(flat))
            self.assertEqual(set(aliases.values()), {s for c in r['eligible'] for s in r['candidates'][c]['spans']})
            self.assertTrue({s for a in r['answer'] for s in a['spans']} <= set(aliases.values()))
            reports = grouped(flat)['results_by_report'].values()
            self.assertEqual({k: v for d in reports for k, v in d['sources'].items()}, flat['sources'])
            self.assertCountEqual([f for d in reports for f in d['findings']], flat['findings'])
            self.assertFalse(any(k in WRITE for k in ('P5', 'baseline', 'winner')))

    def test_edit(self):
        a = dict(text='First.', source_ids=['S1'])
        b = dict(text='Next.', source_ids=['S1'])
        c = dict(text='New.', source_ids=['S2'])
        src = {'S1', 'S2'}
        self.assertEqual(patch([a, b], dict(action='replace', position=2), c, src)[0], [a, c])
        self.assertEqual(patch([a, b], dict(action='insert', position=2), c, src)[0], [a, c, b])
        self.assertEqual(patch([a], dict(action='replace', position=1), c, src)[0], [a])
        self.assertEqual(patch([a, b], dict(action='delete', position=0), None, src)[0], [a, b])
        self.assertFalse(validate([a], {'S2'}))
        self.assertFalse(validate([a] * 11, src))
        self.assertFalse(validate([], src))
