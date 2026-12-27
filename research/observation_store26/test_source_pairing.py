"""Offline S64 tests. All shipments, reports and quantities are fictional."""
from copy import deepcopy
import json
from unittest import TestCase

from .source_pairing import pair
from .test_sibling_ledger import finding, node, span


class PairingTest(TestCase):
    def setUp(self):
        self.spans = {s['id']: s for s in [
            span('label', 'Copper Pier dispatch', view='title'),
            span('dock', 'East sent 18 crates; west sent 18 crates. Loss was 5.5%.'),
            span('copy', 'South sent 15 parcels.'),
            span('vans', 'Both shifts used vans.'),
            span('night', 'Departures were logged overnight.'),
        ]}
        self.g = node(finding('East sent 18 crates in 2086.', context='vans'))
        self.b = node(finding('East sent 18 crates.', context='night'),
                      finding('West sent 18 crates.'), finding('South sent 15 parcels.', 'copy'))

    def test_ambiguous_measurements(self):
        p = pair(self.g, self.b, self.spans, 0)
        self.assertTrue(p['ok'], p)
        self.assertEqual(p['summary']['exact_result_indices'], [0, 1])
        self.assertFalse(p['summary']['unique_graph_candidate'])
        self.assertEqual(p['guided']['numbers']['proposal_only'], ['2086'])
        self.assertIn('number', p['guided']['flags'])
        for b in p['blind']:
            self.assertEqual(b['numeric_delta']['matched_values']['shared'], ['18'])
            self.assertEqual(len(b['numbers']['occurrences'][0]['source_positions']), 2)
            self.assertTrue(b['numbers']['occurrences'][0]['repeated'])
            self.assertEqual(b['on_guided_path']['context_ids'], ['vans'])
            self.assertTrue(b['on_guided_path']['flag_free'])

    def test_surfaces_and_aliases(self):
        self.b['findings'] = self.b['findings'][:1] * 2
        p = pair(self.b, self.b, self.spans, 0)
        self.assertTrue(p['summary']['unique_graph_candidate'])
        self.assertFalse(p['summary']['unique_exact_row'])
        self.assertTrue(p['blind'][0]['same_text_path'])
        self.assertEqual(p['summary']['exact_alias_groups'], [[0, 1]])
        self.assertEqual(p['blind'][0]['on_guided_path']['duplicates']['guided'], [0, 1])

    def test_nonexact_order_and_overlap(self):
        g = node(finding('Both routes sent crates.', 'dock copy'))
        b = node(*[finding('Routes were compared.', result) for result in
                   ('dock', 'copy dock', 'dock copy night', 'dock night', 'night')])
        p = pair(g, b, self.spans, 0)
        self.assertEqual([r['result_relation'] for r in p['blind']],
                         ['subset', 'reordered', 'superset', 'partial'])
        self.assertTrue(all(r['on_guided_path'] is None for r in p['blind']))

    def test_unseen_attachment(self):
        self.g.update(name='Copper Pier', edges={'identity': ['label']})
        self.b['findings'][0]['text'] = 'Copper Pier sent 18 crates.'
        row = pair(self.g, self.b, self.spans, 0)['blind'][0]['on_guided_path']
        self.assertTrue(row['path_drift'])
        self.assertEqual(row['witness_context_ids'], ['vans', 'label'])
        self.assertFalse(row['flag_free'])

    def test_order_and_map_fields(self):
        for k, v in [('sources', self.b['sources'][::-1]), ('key', 'other'), ('error', 'abstain'),
                     ('response', {}), ('registrations', {'missing': ['dock']}),
                     ('edges', {'conditions': ['label']}), ('stage', 'study_check')]:
            for path in [(dict(self.g, **{k:v}), self.b), (self.g, dict(self.b, **{k:v}))]:
                self.invalid(pair(*path, self.spans, 0))

    def invalid(self, p):
        self.assertEqual(set(p), {'ok', 'code'})
        self.assertFalse(p['ok'])

    def test_dangling_invalid_and_title(self):
        for v in (finding('No parcels.', 'label'), finding('No parcels.', 'dock dock'),
                  finding('No parcels.', 'dock', 'dock'), finding('No parcels.', 'foreign'),
                  finding('No parcels.', ''), dict(self.b['findings'][0], bindings={'conditions': ['vans']})):
            self.invalid(pair(self.g, node(self.b['findings'][0], v), self.spans, 0))
        for index in (-1, True, 1, '0', None):
            self.invalid(pair(self.g, self.b, self.spans, index))
        self.spans['vans']['key'] = 'another'
        self.invalid(pair(self.g, self.b, self.spans, 0))

    def test_numeric_inventory_does_not_rank(self):
        p = pair(self.g, node(finding('Loss was 5.5%.'), finding('East sent 18 crates.')),
                 self.spans, 0)
        self.assertEqual(len(p['blind']), 2)
        self.assertEqual(p['blind'][0]['numeric_delta']['matched_values'],
                         {'shared': [], 'omitted': ['18'], 'additional': ['5.5%']})
        self.assertFalse(p['summary']['unique_graph_candidate'])

    def test_roles_are_proposal_local(self):
        self.g['edges'] = {'conditions':['vans']}
        expected = {'conditions': ['vans']}
        self.assertEqual(pair(self.g, self.b, self.spans, 0)['guided']['bindings'], expected)
        self.g['findings'][0]['bindings'] = expected
        self.assertEqual(pair(self.g, self.b, self.spans, 0)['guided']['bindings'], expected)
        self.g['findings'][0]['bindings'] = {}
        self.invalid(pair(self.g, self.b, self.spans, 0))

    def test_pure_and_no_prose(self):
        args = (self.g, self.b, self.spans, 0)
        old = deepcopy(args)
        p = pair(*args)
        self.assertEqual(p, pair(*args))
        self.assertEqual(old, args)
        self.assertNotIn('crates', json.dumps(p))
        self.spans['label']['tag'] = 'irrelevant'
        self.assertEqual(pair(*args), p)
        p['guided']['path_ids'].clear()
        self.assertEqual(pair(*args)['guided']['path_ids'], ['dock', 'vans'])
