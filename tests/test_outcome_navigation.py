"""Only synthetic depot inventories. No transport, external traces or labels."""
import copy
import json
import unittest

from medharness import full_writer as fw, outcome_navigation as nav, study_binding
from medharness.pipeline import State, Harness


def fixture(names=('CEDAR', 'BIRCH'), codes=('', ''), named=True):
    s = State('toy', 'Compare stock errors under scanning versus manual counting at two depots.')
    pool = {}
    for i, (name, code) in enumerate(zip(names, codes), 1):
        key = str(100 + i)
        context = f'The {name} study compared a scanner to manual counting at a depot{code}.'
        result = 'Weekly stock errors fell with the scanner.'
        doc = dict(key=key, pmid=key, title=f'Warehouse inventory audit {i}', year=2030,
                   abstract=context + ' ' + result, pub_types=[])
        s.docs[key] = doc
        lines = Harness.spans_of(None, doc)
        s.spans.update({r['id']: r for r in lines})
        text = (f'In {name}, ' if named else 'At the depot, ') + 'the scanner reduced weekly stock errors.'
        item = dict(text=text, result=[3], context=[2])
        node = study_binding.graph(lines, dict(name=name, identity=2, findings=[item]))
        s.events.append(dict(stage='study_map', error=None, **node))
        row = dict(text=text, spans=[key+'#a1', key+'#a0'])
        pool['C'+str(i)] = row
        s.events.append(dict(stage='study_check', key=key, result_ids=[key+'#a1'],
                             candidate=row, error=None, accepted=True, flags=[], response=dict(supported=True)))
    s.events += [
        dict(stage='scope_pool', candidates=pool, eligible=list(pool),
             facets=[dict(ids=[cid], part='Site '+cid) for cid in pool]),
        dict(stage='scope_pick', response=dict(ids=list(pool)), error=None),
        dict(stage='scope_revision', response=dict(violations=[]), error=None),
        dict(stage='contrast', response=dict(left='C2', right='C1', kind='agree',
             text='This upstream statement must never appear in navigation.'), error=None),
        dict(stage='contrast_check', response=dict(supported=True), error=None)]
    rel = dict(text=s.events[-2]['response']['text'], spans=pool['C2']['spans'] + pool['C1']['spans'])
    s.answer = [*pool.values(), rel]
    s.evidence = list(rel['spans'])
    s.events.append(dict(stage='scope_merge', selected=list(pool), relation=rel,
                         fallback=False, answer=copy.deepcopy(s.answer)))
    return s


def event(s, stage):
    return next(e for e in s.events if e['stage'] == stage)


def gate(s):
    return nav.qualify(s, *fw.project(s)[:2])


class Qualification(unittest.TestCase):
    def refuse(self, s, reason=None):
        review = gate(s)
        self.assertFalse(review['eligible'], review)
        self.assertIsNone(review['navigation'])
        if reason:
            self.assertEqual(review['reason'], reason)

    def test_real_projection_and_pure_join(self):
        s = fixture()
        before = copy.deepcopy(s)
        payload, aliases, excluded = fw.project(s)
        audit = nav.qualify(s, payload, aliases)
        self.assertTrue(audit['eligible'], audit)
        self.assertEqual(excluded, [3])
        self.assertEqual([x['check_events'] for x in audit['side_checks']], [[4], [2]])
        self.assertEqual(audit['contrast_check_event'], 9)
        for i, side in enumerate(audit['navigation']['sides'], 1):
            self.assertEqual(side['card'], 'U'+str(i))
            self.assertEqual([aliases[x] for x in side['result']+side['context']], s.answer[i-1]['spans'])
            self.assertEqual(side['identity'], side['context'][0])
        self.assertEqual(s, before)
        self.assertEqual(gate(s), audit)

    def test_no_stance_or_order_leak(self):
        s = fixture()
        previous = gate(s)['navigation']
        raw = json.dumps(previous)
        for forbidden in ('agree', 'upstream statement', 'C2', 'supported": true', 'CEDAR'):
            self.assertNotIn(forbidden, raw)
        event(s, 'contrast')['response'].update(kind='mixed', left='C1', right='C2',
                                               text='A different untrusted judgment from the same inputs.')
        rel = dict(text=event(s, 'contrast')['response']['text'],
                   spans=s.answer[0]['spans'] + s.answer[1]['spans'])
        s.answer[2] = rel
        s.events[-1].update(relation=rel, answer=copy.deepcopy(s.answer))
        self.assertEqual(gate(s)['navigation'], previous)

    def test_prior_report_check(self):
        s = fixture()
        s.events.insert(1, dict(stage='report_read', sources=s.events[0]['sources'], key='101', error=None))
        s.events[2].update(stage='report_check', context_ids=['101#a0'])
        self.assertTrue(gate(s)['eligible'])
        s.events[1], s.events[2] = s.events[2], s.events[1]
        self.refuse(s)

    def test_bound_registration_instead_of_name(self):
        s = fixture(codes=(' under NCT12345678', ' under NCT23456789'), named=False)
        self.assertEqual([x['anchor_kind'] for x in gate(s)['side_checks']], ['mapped_registration']*2)
        self.assertTrue(gate(s)['eligible'])
        s.events[0]['registrations']['NCT12345678'] = ['101#t']
        self.refuse(s)

    def test_no_group_author_or_question_anchor(self):
        s = fixture(named=False)
        s.question += ' CEDAR, BIRCH'
        s.docs['101']['authors'] = ['CEDAR group']
        s.events[0]['edges'] = {'population': ['101#a0']}
        self.refuse(s, 'unbound_side')

    def test_map_identity_unbound_or_duplicate(self):
        s = fixture()
        s.events[0]['edges']['identity'] = ['101#t']
        self.refuse(s)
        s = fixture()
        s.events.insert(1, copy.deepcopy(s.events[0]))
        self.refuse(s)

    def test_collisions(self):
        self.refuse(fixture(names=('CEDAR', 'CEDAR')), 'identity_collision')
        self.refuse(fixture(codes=(' NCT12345678', ' NCT12345678')), 'same_report_or_registration')
        self.refuse(fixture(codes=(' NCT12345678 ISRCTN12345678', '')))
        s = fixture()
        s.docs['101']['doi'], s.docs['102']['doi'] = 'Doi/A', 'doi/a'
        self.refuse(s, 'identity_collision')
        s = fixture()
        s.docs['101']['pub_types'] = ['Meta-Analysis']
        self.refuse(s)

    def test_reconsider_may_append_but_not_duplicate_or_replace(self):
        s = fixture()
        s.answer.append(dict(text='Additional detail.', spans=['101#a0']))
        self.assertTrue(gate(s)['eligible'])
        s.answer.append(copy.deepcopy(s.answer[0]))
        self.refuse(s, 'unbound_side')
        s = fixture()
        s.answer.reverse()
        self.refuse(s, 'broken_merge')

    def test_signature_and_role_must_be_unique(self):
        for key, value in [('text', 'An earlier finding.'), ('spans', ['101#a1'])]:
            s = fixture()
            s.events[1]['candidate'] = dict(s.events[1]['candidate'], **{key: value})
            self.refuse(s)
        s = fixture()
        s.events.insert(2, dict(s.events[1], result_ids=['101#a1','101#a0']))
        self.refuse(s)
        s = fixture()
        s.events.insert(2, dict(s.events[1], accepted=False, response=dict(supported=False)))
        self.refuse(s)

    def test_no_claim_only_or_false_verdict(self):
        s = fixture()
        s.events[1] = dict(stage='claim_decision', result=s.answer[0])
        self.refuse(s, 'unbound_side')
        for mod in (dict(accepted=False), dict(flags=['bad']), dict(response={'supported': 1})):
            s = fixture()
            s.events[1].update(mod)
            self.refuse(s)
        for mod in (dict(error='length'), dict(response={'supported': False})):
            s = fixture()
            event(s, 'contrast_check').update(mod)
            self.refuse(s, 'unconfirmed_contrast')

    def test_stale_or_incomplete_sources(self):
        s = fixture()
        s.spans['102#a1']['text'] += ' Updated.'
        self.refuse(s)
        s = fixture()
        s.events[0]['sources'].remove('101#a0')
        self.refuse(s)
        s = fixture()
        data, aliases, _ = fw.project(s)
        aliases['S2'] = aliases['S3']
        self.assertEqual(nav.qualify(s, data, aliases)['reason'], 'projection_mismatch')

    def test_no_merge_or_interrupted_chain(self):
        s = fixture()
        s.events[-1]['relation'] = None
        self.refuse(s, 'no_live_relation')
        s = fixture()
        s.events.insert(-1, dict(stage='other'))
        self.refuse(s)
        s = fixture()
        s.events[-1]['fallback'] = True
        self.refuse(s, 'no_live_relation')
        s = fixture()
        event(s, 'scope_pool')['eligible'].pop()
        self.refuse(s, 'not_selected')
        s = fixture()
        v = dict(violations=[dict(id='C1', reason='out of scope')])
        event(s, 'scope_revision')['response'] = v
        s.events.insert(-3, dict(stage='scope_appeal', response=v, error=None))
        self.refuse(s, 'withheld')
