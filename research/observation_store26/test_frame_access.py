"""Invented checklist for addresses, not an oracle for intervention semantics."""
from copy import deepcopy
import unittest

from . import frame_access as a, frame_paths as old


def fixture():
    paths = [['S1', 'S2'], ['S1'], ['S2', 'S1'], ['S1', 'S3'], ['S1','S4']]
    cards = [dict(id=f'U{i}', text='A fallible lead.', source_ids=z)
             for i, z in enumerate(paths, 1)]
    src = {f'S{i}': dict(text=t, title='Star Mill', view='abstract', section='text',
                         record_id='Blue' if i != 4 else 'Red', year=None)
           for i, t in enumerate(['Fine sheets cost 12.75 units; broad sheets cost 23.1 units.',
                                  'Measure during the autumn sale.', 'At store opening.',
                                  'From the other mill.'], 1)}
    return dict(question='How much did each size cost?', sources=src, cards=cards)


def item(phrase='Fine sheets cost 12.75 units', fields=None):
    return dict(anchor=dict(s='S1', q=phrase), fields=fields or [])


def resolve(p, *raw):
    msg = dict(rows=list(raw))
    saved = deepcopy((p, msg))
    v, log = a.apply(p, msg)
    assert (p, msg) == saved
    assert log == old.apply(p, msg)[1]
    assert {k:v[k] for k in p} == p
    return v.get('result_frames', {}).get('rows', [])


class Access(unittest.TestCase):
    def test_identical_wire(self):
        p = fixture()
        self.assertEqual(a.request(p), old.request(p))
        self.assertEqual(a.request(p), a.request(dict(p, cards=[])))

    def test_shared_line(self):
        p = fixture()
        rows = resolve(p, item(), item('broad sheets cost 23.1 units'))
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]['anchor'], rows[1]['anchor'])
        for row in rows:
            self.assertEqual(row['via'], ['U1', 'U2', 'U3', 'U4'])
            self.assertNotIn('u',row)

    def test_every_field(self):
        row, = resolve(fixture(), item(fields=[dict(role='time',s='S2',q='autumn sale')]))
        self.assertEqual(row['via'], ['U1','U3'])
        self.assertEqual(row['time'], ['S2','autumn sale'])

    def test_no_union_or_cross_report(self):
        row, = resolve(fixture(), item(fields=[dict(role='time',s='S2',q='autumn sale'),
                        dict(role='study',s='S4',q='other mill')]))
        self.assertEqual(set(row), {'via','anchor'})
        self.assertNotIn('U5',row['via'])

    def test_ambiguous_sets(self):
        p = fixture()
        p['cards'].pop(1)
        self.assertFalse(resolve(p, item()))

    def test_partial_quantity(self):
        p = fixture()
        for r in ([], [item('Fine sheets cost 12')], [dict(item(), u='U1')]):
            self.assertIs(a.apply(p,dict(rows=r))[0], p)

    def test_prose_independence(self):
        p = fixture()
        x = resolve(p, item())
        for card in p['cards']:
            card['text']='Other size, different year.'
        self.assertEqual(resolve(p,item()), x)
