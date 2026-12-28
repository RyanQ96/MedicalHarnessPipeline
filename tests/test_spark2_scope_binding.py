"""Scoped-claim verifier: the result must be cited before any extra context."""
import asyncio
import json
import unittest

from spark2 import scope
from spark2.pipeline import to_submission
from test_spark2_subset import fixture, KEEP


class Gate:
    def __init__(self, bad=None, veto=False):
        self.bad = bad or {}
        self.veto = veto
        self.requests = {}

    async def chat(self, messages, **kw):
        stage = kw['tag']
        self.requests[stage] = json.loads(messages[-1]['content'])
        if stage == 'scope_propose':
            return KEEP.copy()
        out = dict.fromkeys(kw['schema']['required'], 'pass')
        if stage == 'scope_local':
            out.update(method='1:s1', result='1:s2', estimate_population='named_subset',
                       original_wording='omitted_restriction')
            out.update(self.bad)
        elif self.veto:
            out['preservation'] = 'unclear'
        return out


BRIDGE = 'For the sensor subset, the express route reduced arrival delay.'


class TestScopeBinding(unittest.TestCase):
    def run_case(self, model, state, lines=(BRIDGE,), bridge=True):
        t = fixture()
        t['cfg'].update(scope_binding=True, scope_bridge=bridge)
        t['packets'][0]['units'].extend(dict(id=f's{k}', text=line, section='Abstract > Conclusions')
                                        for k, line in enumerate(lines, 3))
        before = to_submission(t)
        asyncio.run(scope.refine(t, model))
        after = to_submission(t)
        self.assertEqual(t['scope_audit']['state'], state, t['scope_audit'])
        if state != 'accept':
            self.assertEqual(before, after)
        else:
            self.assertEqual(after['references'], model.requests['scope_whole']['proposed']['references'])
            self.assertEqual(after['response_str'].replace(' (sensor subset)', ''), before['response_str'])
        return t['scope_audit']['added']

    def test_added_is_visible_to_both_checks_and_export(self):
        model = Gate()
        self.assertEqual(self.run_case(model, 'accept'), ['1:s3'])
        self.assertEqual(model.requests['scope_local']['report']['units']['1:s3'], BRIDGE)
        self.assertIn(BRIDGE, model.requests['scope_whole']['proposed']['references'][0]['ref_excerpt'])

    def test_witness_must_be_prior_result_not_method_or_supplement(self):
        for k, val in [('method', '1:s2'), ('result', '1:s1'), ('result', '1:s3'),
                       ('result', 'none'), ('estimate_population', 'parent'),
                       ('original_wording', 'already_scoped'), ('endpoint_and_window', 'unclear'),
                       ('direction_and_strength', 'fail')]:
            model = Gate({k: val})
            self.run_case(model, 'reject_local')
            self.assertNotIn('scope_whole', model.requests)

    def test_repeated_result_scope_is_not_a_second_analysis(self):
        t = fixture(result='In the sensor subset, the express route reduced arrival delay by 8% versus control.')
        t['cfg'].update(scope_binding=True, scope_bridge=True)
        model = Gate()
        asyncio.run(scope.refine(t, model))
        self.assertEqual(t['scope_audit']['state'], 'accept')
        self.assertEqual(model.requests['scope_local']['old_lead'], 'Within NORTH')
        self.assertNotIn('finding', model.requests['scope_local'])
        t = fixture(result='In the other subset, the express route reduced arrival delay by 8% versus control.')
        t['cfg'].update(scope_binding=True, scope_bridge=True)
        asyncio.run(scope.refine(t, Gate()))
        self.assertEqual(t['scope_audit']['state'], 'keep')

    def test_distinguish_eligibility_from_analysis(self):
        for fields, expected in [({'enrollment': '1:s0'}, 'accept'),
                                 ({'enrollment': '1:s1', 'method': '1:s0'}, 'reject_local'),
                                 ({'enrollment': '1:s1'}, 'reject_local'),
                                 ({'enrollment': '1:s0', 'method': 'none'}, 'reject_local')]:
            t = fixture()
            t['cfg'].update(scope_binding=True, scope_bridge=True)
            units = t['packets'][0]['units']
            units[0]['section'] = 'Methods'
            units[1]['section'] = 'Results'
            units.insert(0, dict(id='s0', text='NORTH enrolled commuters, including sensor users.',
                                 section='Methods'))
            t['cards'][0]['context'].append('s0')
            model = Gate(fields)
            asyncio.run(scope.refine(t, model))
            self.assertEqual(t['scope_audit']['state'], expected, t['scope_audit'])
            self.assertEqual(model.requests['scope_local']['report_sections']['1:s0'], 'Methods')

    def test_whole_veto_discards_extra_units_too(self):
        self.run_case(Gate(veto=True), 'reject_whole')

    def test_no_expansion_when_ambiguous_irrelevant_or_off(self):
        self.assertFalse(self.run_case(Gate(), 'accept', bridge=False))
        self.assertFalse(self.run_case(Gate(), 'accept', lines=[BRIDGE, BRIDGE]))
        self.assertFalse(self.run_case(Gate(), 'accept', lines=['The express route costs more.']))
        self.assertFalse(self.run_case(Gate(), 'accept', lines=['The sensor subset was described.']))
