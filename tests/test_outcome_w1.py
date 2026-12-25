"""Synthetic depots. Scripted replies test plumbing, not scientific performance."""
import copy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import export, full_writer as fw, scope_synthesis as scope
from medharness.pipeline import Harness
from test_outcome_navigation import fixture, gate, event

OFF = dict(enabled=True, order='uses_first', revision='preserve_explicit',
           outcome_map='off', relation_completion=True)
ON = dict(OFF, outcome_navigation=True)
PAIR = dict(uses=['U2', 'U1'], text='Both BIRCH and CEDAR observed fewer stock errors with scanning.')
ONE = dict(uses=['U1'], text='In CEDAR, the scanner reduced weekly stock errors.')
TWO = dict(uses=['U2'], text='In BIRCH, the scanner reduced weekly stock errors.')


def user(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


class Backend:
    def __init__(self, rows=(PAIR, ONE, TWO), reject=(), whole=(), safe=True, broken=None):
        self.rows = list(rows)
        self.reject, self.whole, self.safe = reject, whole, safe
        self.broken, self.calls = broken, {}

    def __call__(self, tag, raw):
        assert tag not in self.calls, 'retry'
        self.calls[tag] = raw
        data = user(raw)
        if tag == 'write':
            value = dict(sentences=self.rows)
        elif tag == 'complete' and 'summary' in data:
            value = dict(decision='keep', witnesses=[])
        elif tag == 'complete':
            value = {p['position']: p['draft'] for p in data['positions']}
        elif tag == 'local':
            value = dict(sentences=[dict(index=c['index'], supported=c['index'] not in self.reject,
                                         defect='') for c in data['cases']])
        elif tag == 'whole':
            value = dict(reject=list(self.whole), residual_safe=self.safe, defect='')
        else:
            raise AssertionError(tag)
        reply = dict(finish='stop', prompt=100, completion=20, value=value)
        if self.broken and self.broken[0] == tag:
            if self.broken[1] == 'io':
                raise OSError('synthetic failure')
            reply.update(self.broken[1])
        return reply


def replay(state, opt, *, writer=fw, **kw):
    backend = Backend(**kw)
    s = copy.deepcopy(state)
    writer.deliver(SimpleNamespace(cfg={'full_writer': opt}), s, backend=backend)
    return backend.calls, s, s.events[-1]


def stable(s):
    s = copy.deepcopy(s)
    for e in s.events:
        if e['stage'].startswith('full_writer'):
            e.pop('elapsed', None)
            e.pop('seconds', None)
            if e.get('usage'):
                e['usage'].pop('seconds', None)
    return s


class Navigation(unittest.TestCase):
    def test_producer_through_native_compare(self):
        for limit in (10, 2):
            s = fixture()
            pool = event(s, 'scope_pool')
            s.answer, s.evidence = [], []
            s.events = s.events[:s.events.index(pool)+1]
            nodes = {n['key']: n for n in s.events if n['stage'] == 'study_map'}
            answers = [dict(ids=['C2','C1']), dict(violations=[]),
                       dict(left='C1', right='C2', text='Weekly errors fell at both depots.', kind='agree'),
                       dict(supported=True)]
            h = SimpleNamespace(llm=object(), cfg={'focus': {'max_sentences': limit}, 'verifier': {},
                                                   'scope_synthesis': {'guard_challenged_fills': True}})
            with patch.object(scope, 'LLM', return_value=object()), patch.object(
                    scope.study_binding, 'ask', side_effect=[(r, None, None) for r in answers]):
                scope.finish(h, s, (pool['candidates'], nodes, pool['facets']), 'G')
            self.assertEqual(gate(s)['eligible'], limit > 2)
            if limit > 2:
                self.assertEqual(gate(s)['side_checks'][0]['card'], 'U2')

    def test_request_exact_diff_and_real_wire(self):
        s = fixture()
        before = copy.deepcopy(s)
        with patch.object(fw, '_local', side_effect=AssertionError('unexpected transport')):
            preview = fw.navigation_preflight(s, ON)
        self.assertEqual(s, before)
        self.assertTrue(preview['audit']['eligible'])
        off, old, _ = replay(s, OFF)
        on, new, report = replay(s, ON)
        self.assertEqual(list(on), ['write', 'complete', 'local', 'whole'])
        for key, calls in [('control',off), ('candidate',on)]:
            self.assertEqual(preview[key], calls['write'])
            self.assertEqual(preview[key+'_sha256'], sha256(calls['write']).hexdigest())
        self.assertGreater(preview['delta_bytes'], 0)
        raw = json.loads(on['write'])
        data = user(on['write'])
        self.assertEqual(data.pop('comparison_to_check'), preview['audit']['navigation'])
        self.assertEqual(data, user(off['write']))
        raw['messages'][1]['content'] = fw.protocol.line(data)
        self.assertEqual(raw, json.loads(off['write']))
        # With identical scripted choices, every later request is identical.
        for phase in ('complete', 'local', 'whole'):
            self.assertEqual(off[phase], on[phase])
        self.assertEqual(old.answer, new.answer)
        self.assertEqual(sum(json.loads(raw)['max_tokens'] for raw in on.values()), 10240)
        for e in new.events[-5:-1]:
            tag = e['stage'].removeprefix('full_writer_')
            self.assertEqual(sha256(on[tag]).hexdigest(), e['request_sha256'])
        self.assertEqual(report['relation_completion']['status'], 'off_path')

    def test_harness_to_submission(self):
        s = fixture()
        b = Backend()
        h = object.__new__(Harness)
        h.cfg = {'full_writer': ON}
        with patch.object(h, 'initial', return_value=(s,False)), patch.object(h, 'finish_initial', return_value=s), patch.object(
                fw,'_local',side_effect=lambda cfg, role, raw: b('complete' if 'positions' in user(raw) else role,raw)):
            state = h.run(s.qid,s.question)
        audit = state.events[-1]['outcome_navigation']
        self.assertEqual(audit['paired_draft_positions'], [1])
        self.assertEqual(audit['paired_kept_positions'], [1])
        self.assertFalse(audit['blocked_upstream_fallback'])
        row = export.render(state, 'team', 'run')
        self.assertEqual(export.verbatim_issues(state), [])
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1','2'])
        self.assertEqual(row['sentences'][1]['sentence2']['supported_citations'], ['2'])
        self.assertEqual(row['sentences'][2]['sentence3']['supported_citations'], ['1'])
        self.assertEqual([r['record_id'] for r in row['references']], ['PMID: 102','PMID: 101'])
        self.assertEqual(state.answer[0]['spans'], ['102#a1','102#a0','101#a1','101#a0'])
        self.assertEqual([r['ref_excerpt'] for r in row['references']],
                         [' ... '.join(state.spans[k+t]['text'] for t in ('#a1','#a0')) for k in ('102','101')])
        self.assertNotIn('upstream statement', row['response_str'])

    def test_no_auto_citation_or_extra_pass(self):
        for completion in (True,False):
            opt = dict(ON, relation_completion=completion)
            calls, s, report = replay(fixture(), opt, rows=[ONE])
            self.assertIn('comparison_to_check',user(calls['write']))
            self.assertEqual(report['outcome_navigation']['paired_draft_positions'], [])
            self.assertEqual(s.answer[0]['spans'], ['101#a1','101#a0'])
            self.assertEqual(len(export.render(s,'a','b')['references']), 1)
            self.assertEqual(len(calls),4)

    def test_static_and_partial_local_global(self):
        bad = dict(PAIR, text='Both depots found 947 fewer errors.')
        calls, s, report = replay(fixture(), ON, rows=[bad, ONE, TWO], reject=[2])
        self.assertEqual(report['flags'][0],['unlocated_number'])
        self.assertEqual([r['index'] for r in user(calls['local'])['cases']], [3,2])
        self.assertEqual([r['index'] for r in user(calls['whole'])['answer']], [3])
        self.assertEqual(s.answer, [fixture().answer[1]])
        for kwargs in (dict(whole=[1]), dict(reject=[1])):
            calls, s, report = replay(fixture(), ON, **kwargs)
            self.assertEqual(report['outcome_navigation']['paired_draft_positions'], [1])
            self.assertEqual(report['outcome_navigation']['paired_kept_positions'], [])
            self.assertEqual(s.answer, fixture().answer[:2])
            self.assertFalse(report['fallback'])
            self.assertEqual(len(calls),4)

    def test_failed_treatment_never_exports_upstream(self):
        for kwargs, n in [
            (dict(broken=('write', dict(finish='length'))),1),
            (dict(broken=('write', dict(prompt=30721))),1),
            (dict(broken=('complete', dict(value={}))),2),
            (dict(rows=[dict(ONE, text='There were 5483 errors.')]),2),
            (dict(reject=[1,2,3]),3),
            (dict(broken=('local', dict(value={'sentences':[]}))),3),
            (dict(broken=('whole','io')),4),
            (dict(whole=[8]),4), (dict(whole=[1,2,3]),4), (dict(safe=False),4),
        ]:
            with self.subTest(kwargs=kwargs):
                calls, s, r = replay(fixture(), ON, **kwargs)
                self.assertEqual((len(calls),r['attempts']),(n,n))
                self.assertTrue(r['fallback'] and r['outcome_navigation']['blocked_upstream_fallback'])
                self.assertEqual(r['original'],fixture().answer)
                self.assertEqual(s.answer,[])
                self.assertEqual(export.render(s,'team','a'),export.empty_row(s.qid,s.question,'team','a'))

    def test_no_offer_no_wire_or_fallback_change(self):
        for s in (fixture(named=False),fixture(names=('CEDAR','CEDAR'))):
            preview = fw.navigation_preflight(s,ON)
            self.assertEqual(preview['delta_bytes'],0)
            self.assertEqual(preview['control'],preview['candidate'])
            for safe in (True,False):
                base, original, _ = replay(s,OFF,safe=safe)
                on, new, report = replay(s,ON,safe=safe)
                self.assertNotIn('outcome_navigation',report)
                self.assertEqual(on,base)
                self.assertEqual(stable(original),stable(new))
                if not safe:
                    self.assertEqual(new.answer,s.answer)

    def test_empty_projection(self):
        s = fixture()
        s.answer = [s.answer[-1]]
        p = fw.navigation_preflight(s,ON)
        self.assertIsNone(p['control'])
        self.assertIsNone(p['candidate_sha256'])
        calls, state, report = replay(s, ON)
        self.assertEqual(calls,{})
        self.assertEqual(report['reason'],'no_single_report')
        self.assertEqual(s.answer,state.answer)

    def test_no_stacked_treatments(self):
        for mod in [dict(relation_witnesses=True), dict(evidence_rebind=True), dict(evidence_menu=True),
                    dict(outcome_map='map'), dict(inline_card_evidence=True), dict(order='text_first'),
                    dict(revision='original'), dict(outcome_navigation='true')]:
            with self.assertRaises(ValueError):
                replay(fixture(),dict(ON,**mod))
        with self.assertRaises(ValueError):
            fw.deliver(SimpleNamespace(cfg={'full_writer':ON}),fixture(),backend=Backend(),shared_write=(b'',b''))

    def test_two_scripted_approvals_can_still_pass_a_false_inference(self):
        # Even a purportedly accepted upstream claim and two positive downstream
        # votes could be wrong. A credible-looking pair is not a semantic proof.
        wrong = dict(PAIR, text='Scanning caused identical reductions at the two depots.')
        calls, s, _ = replay(fixture(), ON, rows=[wrong], reject=[1])
        self.assertEqual((len(calls),s.answer),(3,[]))
        _, s, _ = replay(fixture(), ON, rows=[wrong])
        self.assertEqual(s.answer[0]['text'],wrong['text'])

    def test_same_direction_different_uncertainty_remains_locally_reviewable(self):
        s = fixture()
        for k, extra in [('101',' with a statistically significant difference'),
                         ('102',' but the difference was not statistically significant')]:
            doc = s.docs[k]
            doc['abstract'] = doc['abstract'][:-1]+extra+'.'
            s.spans.update({line['id']:line for line in Harness.spans_of(None,doc)})
        descriptive = dict(PAIR, text='Weekly errors fell with scanning in both studies, '
                            'with a significant difference in CEDAR but not in BIRCH.')
        calls, _, report = replay(s, ON, rows=[descriptive])
        check = user(calls['local'])['cases'][0]
        self.assertEqual(check['text'], descriptive['text'])
        self.assertEqual(len(check['excerpts']),4)
        self.assertEqual(check, user(calls['whole'])['answer'][0])
        self.assertTrue(report['outcome_navigation']['eligible'])
        interaction = dict(PAIR, text='The separate significance tests prove a depot interaction.')
        _, survivor, report = replay(s, ON, rows=[interaction, ONE, TWO], whole=[1])
        self.assertEqual(survivor.answer,s.answer[:2])
        self.assertEqual(report['final_indices'],[2,3])

    def test_noncomparable_measurement_can_still_reach_the_question(self):
        # The edge survives even a wrong upstream joint verdict. No words or
        # identical figures are used to infer endpoint equality.
        s = fixture()
        doc = s.docs['102']
        doc['abstract'] = doc['abstract'].replace('Weekly stock errors','Monthly forklift delays')
        s.spans.update({line['id']:line for line in Harness.spans_of(None,doc)})
        row = dict(text='In BIRCH, the scanner reduced monthly forklift delays.', spans=s.answer[1]['spans'])
        s.events[2]['findings'][0]['text'] = row['text']
        s.events[3]['candidate'] = row
        event(s, 'scope_pool')['candidates']['C2'] = row
        s.answer[1] = row
        s.events[-1]['answer'][1] = row
        self.assertTrue(gate(s)['eligible'])
        second = dict(uses=['U2'],text=row['text'])
        calls, output, r = replay(s, ON, rows=[PAIR,ONE,second],reject=[1])
        self.assertEqual(output.answer,[s.answer[0],row])
        self.assertEqual(r['outcome_navigation']['paired_kept_positions'],[])
        self.assertEqual(len(user(calls['whole'])['answer']),2)

    def test_existing_three_report_modes_are_separate(self):
        s = fixture(names=('CEDAR','BIRCH','MAPLE'),
                    codes=(' NCT12345678',' NCT23456789',' NCT34567890'))
        witness, _, _ = replay(s, dict(OFF,relation_completion=False,relation_witnesses=True))
        self.assertIn('witness_options',user(witness['write']))
        self.assertNotIn('comparison_to_check',user(witness['write']))
        rows = [ONE] + [dict(uses=[f'U{i}'],text=f'The {name} depot recorded fewer inventory errors.')
                        for i,name in enumerate(('CEDAR','BIRCH','MAPLE'),1)]
        base, _, _ = replay(s, OFF, rows=rows)
        candidate, _, report = replay(s, ON, rows=rows)
        self.assertIn('comparison_to_check',user(candidate['write']))
        self.assertNotIn('witness_options',user(candidate['write']))
        self.assertIn('summary',user(candidate['complete']))
        self.assertEqual(report['relation_completion']['status'],'keep')
        self.assertEqual(report['relation_completion']['added'],[])
        self.assertEqual(candidate, dict(base,write=candidate['write']))
