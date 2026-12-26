"""Synthetic, nonclinical preservation of earlier observation and binding semantics."""
from copy import deepcopy
from unittest import TestCase, mock
from . import test_condition_links as tile
from . import choices, condition_links, condition_projection as cp
from medharness import _writer_contract as wc, full_writer


class ProjectConditions(TestCase):
    def setUp(self):
        with mock.patch.object(tile, 'DAWN', 'At dawn the blue tiles retained 92% of their gloss.'):
            self.s = tile.fixture()
        self.before = tile.snapshot(self.s)
        self.n = full_writer.project(self.s)
        menu = choices.offer(self.s, self.n)
        self.sel = dict(decisions={v['id']: v['cards'][0] for v in menu.data['menu']}, labels=[])
        self.inputs = (self.s, self.n, menu.wire, self.sel)
        self.base = choices.render(*self.inputs)
        self.ask = cp.offer(self.s, self.n)
        self.vote = tile.votes(self.ask, C01='different_scope', C02='required_scope')

    def tearDown(self):
        self.assertEqual(self.before, tile.snapshot(self.s))
        self.assertEqual(self.n, full_writer.project(self.s))

    def test_origins_and_closed_output(self):
        self.assertEqual(self.ask.wire, wc.wire('local', *self.ask))
        self.assertEqual(self.ask.data['candidates']['C01']['record_id'], 'PMID: tile')
        self.assertNotIn('"uncertain"', self.ask.system.splitlines()[-1])
        self.assertEqual(self.ask.schema, condition_links.offer(self.s, self.n).schema)
        self.assertNotIn('private check', str(self.ask))

    def test_stale_or_abstain_preserves_bytes(self):
        old = condition_links.offer(self.s, self.n)
        for sent, answer in [(old.wire, self.vote), (None, self.vote), (self.ask.wire, {}),
                             (self.ask.wire, tile.votes(self.ask)),
                             (self.ask.wire, tile.votes(self.ask, C02='required_intervention'))]:
            p = cp.prepare(*self.inputs, sent, answer)
            self.assertEqual(p.audit['status'], 'no_op')
            self.assertEqual(p.request.wire, self.base.wire)
            self.assertIs(p.native, self.n)

    def test_reproject_with_frozen_anchors(self):
        p = cp.prepare(*self.inputs, self.ask.wire, self.vote)
        self.assertEqual(p.audit['status'], 'proposed')
        self.assertEqual(p.request.schema, self.base.schema)
        self.assertEqual(p.request.wire, wc.wire('write', *p.request[:3]))
        self.assertNotIn('anchors', p.native[0])
        self.assertNotIn('proposed_context', p.native[0])
        self.assertEqual(p.request.data['cards'], p.native[0]['cards'])
        hint, = p.request.data['proposed_context']
        self.assertEqual(hint['card'], 'U2')
        self.assertEqual(p.native[1][hint['methods']], tile.EDGE)
        self.assertEqual([p.native[1][z] for z in hint['results']], ['tile#a4', 'tile#a0'])
        for old, new in zip(self.base.data['anchors'], p.request.data['anchors'], strict=True):
            self.assertEqual(self.n[1][old['result']], p.native[1][new['result']])
            self.assertEqual(old, dict(new, result=old['result']))
        self.assertEqual([x['estimate'] for x in p.request.data['anchors']], ['92%'])
        self.assertNotIn(tile.EDGE, self.s.evidence)
        self.assertEqual(p.native[2], [2])
        path = lambda triple, i: [triple[1][x] for x in triple[0]['cards'][i]['source_ids']]
        for i in range(3):
            self.assertEqual(path(p.native, i), path(self.n, i) + ([tile.EDGE] if i == 1 else []))

    def test_alias_drift_rejected(self):
        p = cp.prepare(*self.inputs, self.ask.wire, self.vote)
        a = deepcopy(self.base.data['anchors'])
        a[0]['at'] = [0, 1]
        with self.assertRaises(ValueError):
            cp._remap(a, self.n, p.native)
        a[0]['card'] = 'U1'
        with self.assertRaises(ValueError):
            cp._remap(a, self.n, p.native)

    def test_no_valid_numeric_snapshot(self):
        with self.assertRaises(ValueError):
            cp.prepare(self.s, self.n, b'wrong', self.sel, self.ask.wire, self.vote)
