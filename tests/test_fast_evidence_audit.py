"""Synthetic controls for generation-trace audits, no model, registry or index."""
from copy import deepcopy
from unittest import TestCase

from scripts import fast_evidence_audit as audit


def trace():
    docs = {k: dict(key=k, title='A result', abstract='A comparison showed no clear difference.',
                    pmid=k, pub_types=[], year=2014, rounds={r: weight}, passages={})
            for k, r, weight in [('a', '0', 3), ('b', '0', 2), ('c', '1', 9)]}
    docs['a']['passages']['body'] = dict(section='Discussion', text='An additional clue was reported.')
    spans = {line['id']: line for doc in docs.values() for line in audit.Harness.spans_of(None, doc)}
    events = [dict(stage='retrieve', round=0, total_docs=2),
              dict(stage='select', pool=['a'], spans=['a#a0'])]
    return dict(docs=docs, events=events, spans=spans)


class TestAudit(TestCase):
    def test_no_passage_or_document_backdating(self):
        t = trace()
        rank, known, _ = audit.initial(t)
        self.assertEqual(rank, ['a', 'b'])
        self.assertIn('b#a0', known)  # available but not selected
        self.assertNotIn('body.s0', known)
        self.assertNotIn('c#a0', known)
        t['events'][1]['spans'].append('body.s0')
        self.assertIn('body.s0', audit.initial(t)[1])

    def test_fail_closed_on_pool_or_text_change(self):
        t = trace()
        t['events'][1]['pool'] = ['b']
        with self.assertRaises(ValueError):
            audit.initial(t)
        t = trace()
        t['spans']['a#a0']['text'] = 'Different.'
        with self.assertRaises(ValueError):
            audit.initial(t)

    def test_body_and_abstract_are_different_source_blocks(self):
        t = trace()
        p = audit.packet(['a#t', 'a#a0', 'a#a0', 'body.s0'], t['spans'], t['docs'], {'chars': len})
        self.assertEqual((p['docs'], p['lines'], p['segments'], p['titles']), (1, 3, 2, 1))
        self.assertEqual(p['tokens']['chars'], p['chars'])

    def test_first_exposure_not_credited_to_successful_reread(self):
        u = dict(prompt=10, completion=4, seconds=1, model='fake')
        events = trace()['events'] + [dict(stage='compose', usage=u),
                  dict(stage='report_read', sources=['a#a0', 'b#a0'], usage=u),
                  dict(stage='study_map', sources=['a#a0', 'b#a0'], usage=u),
                  dict(stage='study_check', repair=True, usage=u, accepted=True,
                       candidate=dict(text='Corrected result.', spans=['b#a0']))]
        v = audit.provenance(events, {'a#a0', 'b#a0'})
        self.assertEqual(v['first'], {'a#a0': 3, 'b#a0': 4})
        self.assertEqual((v['visits'], v['distinct']), (6, 2))
        self.assertEqual(v['checks'][0][:2], (6, 'repair'))
        self.assertEqual(v['costs']['repair']['new_final'], 0)
        self.assertEqual(v['costs']['report']['new_final'], 1)

    def test_final_index_and_exclusions_not_provisional_uses(self):
        w = dict(original=[dict(spans=['a']), dict(spans=['b'])], excluded_positions=[],
                 uses=[['U1'], ['U2']], final_indices=[2], admitted=[dict(spans=['b'])])
        self.assertEqual(audit.used_positions(w), {'U2'})
        for changed in (dict(final_indices=[0]), dict(excluded_positions=[2]), dict(uses=[[], ['U1']])):
            with self.assertRaises(ValueError):
                audit.used_positions(dict(w, **changed))

    def test_gap_is_not_derived_from_destination(self):
        t = trace()
        rank = audit.initial(t)[0]
        q = 'Which finding was reported in the study (2012)?'
        before = audit.probe(q, rank, t['docs'])
        modified = deepcopy(t)
        modified['docs']['c']['year'] = 2012  # added later
        self.assertEqual(audit.probe(q, rank, modified['docs']), before)
        self.assertTrue(before['gap'])

    def test_retry_requires_a_separate_receipt(self):
        with self.assertRaises(ValueError):
            audit.provenance([dict(stage='compose', usage={'retried': True})], set())
