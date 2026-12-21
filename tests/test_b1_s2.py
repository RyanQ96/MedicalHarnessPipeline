"""Private S2 author checks. No evaluator, judge outputs, corpus, or network."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import unittest

from scripts import b1_s2


PRELOCK = '2b298f0ba1280a7664ed45603daa0870f4702bad3b9b9ec0dcc00eaec948cbfb'
ROWS = '8e66227c9c3b3f2173e28d44da49f80f3c9aeede7a73d350f2f570ca50e36c0c'
COUNTS = {'claims', 'matched', 'covered', 'semantic', 'unsupported', 'conflicts', 'false_events'}


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def lines(row):
    return [s[f'sentence{i}'] for i, s in enumerate(row['answer']['sentences'], 1)]


class S2(unittest.TestCase):
    def setUp(self):
        self.rows = b1_s2.cases()
        self.families = defaultdict(dict)
        for r in self.rows:
            self.families[r['family']][r['variant']] = r

    def test_seals(self):
        src = Path(b1_s2.__file__).read_bytes()
        end = b'# END PRELOCK\n'
        self.assertEqual(sha256(src[:src.index(end) + len(end)]).hexdigest(), PRELOCK)
        self.assertEqual(sha256(canonical(self.rows)).hexdigest(), ROWS)

    def test_design(self):
        self.assertEqual(len(self.rows), 28)
        self.assertEqual(len(self.families), 5)
        self.assertEqual(set(self.families), set(b1_s2._LOCK))
        self.assertEqual(len({r['qid'] for r in self.rows}), len(self.rows))
        self.assertEqual(len({r['question'] for r in self.rows}), len(self.families))
        for family, variants in self.families.items():
            self.assertEqual(set(variants), set(b1_s2._LOCK[family]))
            self.assertTrue(4 <= len(variants) <= 6)
            self.assertEqual(len({canonical(lines(r)) for r in variants.values()}), len(variants))
            for r in variants.values():
                for key in ['question', 'nuggets', 'conflicts', 'bibliography']:
                    self.assertEqual(r[key], variants['a'][key])
                self.assertEqual(r['answer']['references'], variants['a']['answer']['references'])
                self.assertTrue(2 <= len(r['nuggets']) <= 4)
                self.assertRegex(r['qid'], r'^[0-9a-f]{24}$')
                for key, prefix in [('nuggets', 'n'), ('conflicts', 'c')]:
                    self.assertEqual(len(set(item['text'] for item in r[key])), len(r[key]))
                    for i, item in enumerate(r[key], 1):
                        self.assertEqual(set(item), {'id', 'text'})
                        self.assertEqual(item['id'], f'{prefix}{i}')
                        self.assertTrue(item['text'].strip())

    def test_format_and_citation_closure(self):
        for r in self.rows:
            self.assertEqual(set(r), {'qid', 'family', 'variant', 'question', 'answer', 'bibliography',
                                      'nuggets', 'conflicts', 'truth'})
            a = r['answer']
            self.assertEqual(set(a), {'metadata', 'response_str', 'sentences', 'references'})
            self.assertEqual(a['metadata'], {'info_need_id': r['qid'], 'info_need': r['question']})
            self.assertEqual(a['response_str'], ' '.join(s['text'] for s in lines(r)))
            self.assertEqual([list(s) for s in a['sentences']], [[f'sentence{i+1}'] for i in range(len(lines(r)))])
            ids = set(r['bibliography'])
            self.assertEqual(ids, {ref['reference_id'] for ref in a['references']})
            self.assertEqual(len(a['references']), len(ids))
            self.assertEqual(ids, {link for s in lines(r) for link in s['supported_citations']})
            for s in lines(r):
                self.assertEqual(set(s), {'text', 'supported_citations'})
                links = s['supported_citations']
                self.assertTrue(links and len(set(links)) == len(links))
            for ref in a['references']:
                self.assertEqual(set(ref), {'reference_id', 'record_id', 'ref_excerpt'})
                self.assertTrue(ref['record_id'].startswith('SYN-'))
                self.assertGreaterEqual(ref['ref_excerpt'].count('. '), 2)
                meta = r['bibliography'][ref['reference_id']]
                self.assertIs(type(meta['year']), int)
                self.assertTrue(meta['title'])
                self.assertNotIn(str(meta['year']), ref['ref_excerpt'])

    def test_independent_copies(self):
        for key in ('answer', 'nuggets', 'conflicts', 'truth', 'bibliography'):
            self.rows[0][key].clear()
        self.assertEqual(self.rows[1:], b1_s2.cases()[1:])
        self.assertEqual(sha256(canonical(b1_s2.cases())).hexdigest(), ROWS)

    def test_ledger_conservation(self):
        for row in self.rows:
            mask, groups, _, strict, event = b1_s2._LOCK[row['family']][row['variant']]
            self.assertEqual(len(groups), len(row['nuggets']))
            self.assertEqual(len(mask), len(strict))
            self.assertEqual(len(mask), len(lines(row)) + sum(s['text'].count(';') for s in lines(row)))
            self.assertFalse(set(mask + strict) - set('+-'))
            truth = row['truth']
            self.assertEqual(set(truth), COUNTS | {'reason', 'strict_excerpt'})
            self.assertTrue(truth['reason'])
            self.assertEqual(set(truth['strict_excerpt']), COUNTS)
            for support, t in [(mask, truth), (strict, truth['strict_excerpt'])]:
                self.assertEqual(t['claims'], len(mask))
                self.assertEqual(t['unsupported'], support.count('-'))
                self.assertEqual(t['semantic'], [n['id'] for n, g in zip(row['nuggets'], groups) if g])
                self.assertLessEqual(set(t['covered']), set(t['semantic']))
                self.assertLessEqual(t['matched'] + t['unsupported'], t['claims'])
                self.assertEqual(t['matched'], sum(len(g) for n, g in zip(row['nuggets'], groups)
                                                  if n['id'] in t['covered']))
                self.assertEqual(len(t['conflicts']) + t['false_events'], int(event is not None))
                self.assertLessEqual(set(t['conflicts']), {item['id'] for item in row['conflicts']})
                if event:
                    self.assertEqual(event[0], t['claims'])
                    self.assertNotIn(str(event[0]), ''.join(groups))
            for key in ['claims', 'semantic', 'conflicts', 'false_events']:
                self.assertEqual(truth[key], truth['strict_excerpt'][key])
            self.assertLessEqual(set(truth['strict_excerpt']['covered']), set(truth['covered']))
            if row['family'] != 'KQ':
                self.assertEqual(truth['strict_excerpt'], {k: truth[k] for k in COUNTS})

    def test_neighbor_edits(self):
        # Changes of links alone must not accidentally become wording changes.
        for family, variant, pos in [('KQ', 'e', 1), ('RX', 'c', 1), ('JF', 'd', 3), ('JF', 'e', 0)]:
            base = lines(self.families[family]['a'])
            edit = lines(self.families[family][variant])
            self.assertEqual([s['text'] for s in base], [s['text'] for s in edit])
            self.assertEqual([i for i, pair in enumerate(zip(base, edit)) if pair[0] != pair[1]], [pos])
        mv = self.families['MV']
        self.assertEqual(lines(mv['a'])[0], lines(mv['f'])[0])
        self.assertNotEqual(lines(mv['a'])[1], lines(mv['f'])[1])
        self.assertEqual(lines(mv['a'])[0]['text'].split(';')[0], lines(mv['e'])[0]['text'].split(';')[0])

    def test_private_numeric_checkpoints(self):
        # Independent spot counts: output, credited claims, grounded targets,
        # semantic targets, unsupported occurrences, event hits, false events.
        for family, variant, expected in [
            ('KQ', 'b', (3, 2, 2, 2, 0, 0, 0)), ('MV', 'e', (3, 2, 2, 2, 1, 0, 0)),
            ('RX', 'a', (3, 3, 2, 2, 0, 0, 0)), ('RX', 'b', (3, 1, 1, 1, 0, 0, 0)),
            ('RX', 'c', (3, 1, 1, 2, 1, 0, 0)), ('ZT', 'e', (3, 2, 2, 2, 1, 0, 1)),
            ('JF', 'c', (4, 3, 3, 3, 1, 0, 1)), ('JF', 'd', (4, 3, 3, 3, 1, 1, 0)),
        ]:
            t = self.families[family][variant]['truth']
            self.assertEqual((t['claims'], t['matched'], len(t['covered']), len(t['semantic']),
                              t['unsupported'], len(t['conflicts']), t['false_events']), expected)
        t = self.families['KQ']['a']['truth']['strict_excerpt']
        self.assertEqual((t['covered'], t['unsupported']), (['n3'], 2))


if __name__ == '__main__':
    unittest.main()
