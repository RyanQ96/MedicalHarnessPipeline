"""Fictional stock counts only, no live endpoint or database needed."""
import copy
import unittest
from types import SimpleNamespace as NS

from medharness import export, full_writer, registration_carry as rc
from tests import test_qmap_registry as fixture


class SuffixTest(unittest.TestCase):
    def setUp(self):
        base = fixture.CarryTest()
        base.setUp()
        self.s = base.state
        self.s.answer[0]['spans'] = ['s#a0']
        self.s.answer[0]['text'] = 'The count of blue items was 12.'
        self.check = dict(stage='study_check', key='s', candidate_id='P3R1', accepted=True,
                          repair=False, result_ids=['s#a0'], flags=[], error=None,
                          response=dict(supported=True),
                          candidate=dict(text=base.result, spans=['s#a0']))
        self.s.events += [self.check, dict(stage='scope_pool')]
        self.sent = 'Blue had 12 items in ORBIT 41.'

    def other(self, label='ORBIT 32-01'):
        title = 'Old inventory for the ' + label + ' trial.'
        self.s.docs['b'] = dict(key='b', pmid='b', title=title, year=2025)
        self.s.spans['b#t'] = dict(key='b', id='b#t', text=title, view='title', section='Title')
        m = dict(stage='study_map', key='b', error=None, name=label, edges=dict(identity=['b#t']),
                 registrations={}, sources=['b#t'])
        self.s.events.insert(0, m)
        return m

    def proposal(self, text=None):
        a, aliases, _ = full_writer.project(self.s)
        rows = full_writer.expand(a, dict(sentences=[dict(text=text or self.sent, uses=['U1'])]))
        v = self.s, a, aliases, [['U1']], rows
        prior = copy.deepcopy(v)
        revised, additions = rc.apply(*v)
        self.assertEqual(v, prior)
        self.assertEqual(revised[0]['text'], rows[0]['text'])
        if additions:
            self.assertEqual(additions, [dict(position=1, original=['s#a0'], added='s#a2')])
            self.assertEqual([aliases[x] for x in revised[0]['source_ids']], ['s#a0', 's#a2'])
        else:
            self.assertEqual(revised, rows)
        return additions

    def test_checked_body_can_take_exact_suffix(self):
        self.assertTrue(self.proposal())
        self.other()
        self.assertTrue(self.proposal())
        # Only the certified suffix can resolve the unused neighboring version.
        self.assertFalse(self.proposal('In ORBIT 41, blue had 12 items.'))

    def test_quantity_and_scope_are_not_inherited(self):
        for text in ('Blue had 12 items in ORBIT 41A.', 'Blue had 12 items in ORBIT 410.',
                     'Blue had 12 items in ORBIT 41-II.', 'Blue had 12 items in 41.',
                     'Blue had 12 items in ORBIT 41 days.', 'Red had 12 items in ORBIT 41.',
                     'Blue had 41 items in ORBIT 41.', 'Blue had 12 items in the ORBIT 41 extension.',
                     'Blue had 12 items in ORBIT 41 and ORBIT 32.', 'Blue had 12 items in ORBIT 41 in 2021.'):
            self.assertFalse(self.proposal(text), text)
        for body in ('Blue had 41 items.', 'Blue had ４１ items.', 'Blue had 12 items by week 41.',
                     'In a pooled analysis blue had 12 items.', 'Blue had 12 items in the ZEN study.'):
            self.s.events[0]['findings'][0]['text'] = self.check['candidate']['text'] = body
            self.assertFalse(self.proposal(body[:-1] + ' in ORBIT 41.'), body)

    def test_unselected_version_needs_a_distinct_attested_title(self):
        for name in ('ORBIT 41', 'ORBIT 41-01', 'ORBIT 410', 'ORBIT 4', 'ORBIT', 'ORBIT-041', 'ORBIT 41B'):
            self.setUp()
            self.other(name)
            self.assertFalse(self.proposal(), name)
        for change in (lambda m: m.update(error='failure'), lambda m: m.update(sources=[]),
                       lambda m: m.update(name='ORBIT 38'), lambda m: m.update(edges={}),
                       lambda m: m.update(registrations={'NCT00000011': ['b#t']}),
                       lambda m: self.s.answer.append(dict(text='Other.', spans=['b#t']))):
            self.setUp()
            change(self.other())
            self.assertFalse(self.proposal())

    def test_requires_one_exact_prior_check_before_pool(self):
        for change in (lambda c: c.update(key='b'), lambda c: c.update(flags=['number']),
                       lambda c: c.update(accepted=False), lambda c: c.update(repair=True),
                       lambda c: c.update(response=dict(supported=False)), lambda c: c.update(error='failed'),
                       lambda c: c.update(result_ids=['s#a1']), lambda c: c['candidate'].update(text='Other.'),
                       lambda c: self.s.events.insert(1, copy.deepcopy(c)), lambda c: self.s.events.pop(1),
                       lambda c: self.s.events.reverse(), lambda c: self.s.events.insert(1, dict(stage='scope_pool'))):
            self.setUp()
            change(self.check)
            self.assertFalse(self.proposal())

    def test_end_to_end_scripted_vetoes(self):
        self.other()
        for mode in ('off', 'local', 'whole', 'ok'):
            s, calls = copy.deepcopy(self.s), []
            def backend(tag, raw):
                calls.append(tag)
                reply = dict(write=dict(sentences=[dict(uses=['U1'], text=self.sent)]),
                             complete=dict(sentence1=self.sent),
                             local=dict(sentences=[dict(index=1, supported=mode != 'local', defect='')]),
                             whole=dict(reject=[1] if mode == 'whole' else [], residual_safe=True, defect=''))
                return dict(value=reply[tag], finish='stop', prompt=100, completion=5)
            options = dict(enabled=True, order='uses_first', revision='preserve_explicit',
                           relation_completion=True, carry_registration=mode != 'off')
            h = NS(cfg=dict(full_writer=options, study_binding=dict(question_conditioned=True)))
            full_writer.deliver(h, s, backend=backend)
            self.assertEqual(calls, ['write', 'complete', 'local', 'whole'][:{'off':2,'local':3}.get(mode,4)])
            self.assertEqual(s.events[-1]['fallback'], mode != 'ok')
            if mode == 'ok':
                self.assertEqual(s.answer, [dict(text=self.sent, spans=['s#a0','s#a2'])])
                self.assertFalse(export.verbatim_issues(s))
                self.assertIn('ORBIT 41', export.render(s,'stock','counts')['references'][0]['ref_excerpt'])
            else:
                self.assertEqual(s.answer,self.s.answer)
