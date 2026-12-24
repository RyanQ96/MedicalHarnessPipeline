"""Fast v2 Whole only. No data, model or service. All observations and votes are fictional."""
from copy import deepcopy
from itertools import product
from pathlib import Path
import json
import unittest

from jsonschema import Draft202012Validator

from medharness import cli, export, fast_whole as whole
from medharness._writer_contract import global_keep
from medharness.full_writer import _unique
from test_fast_core import A, B, P, Q, Fixture, gap, make, veto


def harness():
    h = make()
    h.cfg['fast'] = cli.load_config(Path(__file__).resolve().parents[1]/'configs/fast_v2.toml')['fast']
    return h


class Keyed(Fixture):
    """Separate backend for the new output contract. Never adapts a legacy Whole vote."""
    def __init__(self, ballot=None, **kw):
        super().__init__(**kw)
        self.ballot = ballot
        self.wires = {}

    def __call__(self, tag, raw):
        assert tag not in self.wires
        self.wires[tag] = raw
        if tag != 'whole':
            return super().__call__(tag, raw)
        req = json.loads(raw)
        self.calls[tag] = req
        schema = req['response_format']['json_schema']['schema']
        Draft202012Validator.check_schema(schema)
        if self.ballot is None:
            keys = list(self.packet(tag)['answer'])
            reply = dict(decisions={k:'keep' for k in keys}, residual='safe')
        else:
            reply = self.ballot
        return dict(prompt=340, completion=req['max_tokens'] if self.maximum else 32,
                    finish='length' if self.length == tag else 'stop', value=reply)


def run(b):
    return harness().run('fixture', Q, fast_backend=b)


def check(s):
    return next(e for e in s.events if e['stage'] == 'fast_whole_check')


class WholeTests(unittest.TestCase):
    def test_exact_wire_control_and_projection(self):
        for lead in [None, gap()]:
            for edits in [{}, {'local':veto('D1')}, {'local':veto('D1', 'U2')}]:
                new = Keyed(gap=lead, edits=edits, maximum=True)
                old = Fixture(gap=lead, edits=edits, maximum=True)
                frozen = {}
                def capture(tag, raw):
                    frozen[tag] = raw
                    return old(tag, raw)
                control = make().run('fixture', Q, fast_backend=capture)
                s = run(new)
                self.assertTrue(s.answer)
                self.assertEqual(list(new.wires), list(frozen))
                self.assertEqual([k for k in frozen if frozen[k] != new.wires[k]], ['whole'])
                self.assertEqual(export.render(s, 't', 's'), export.render(control, 't', 's'))
                self.assertEqual(s.cost()['completion_tokens'], 3584 if lead else 2944)
                self.assertEqual(s.events[-1]['reserved'], s.cost()['completion_tokens'])
                self.assertEqual(s.events[-1]['attempts'], len(frozen))
                self.assertEqual(len(new.wires), 7 if lead else 6)
                old_whole, keyed = old.packet('whole'), new.packet('whole')
                self.assertEqual(old_whole['sources'], keyed['sources'])
                self.assertEqual(old_whole['question'], keyed['question'])
                self.assertEqual(list(check(s)['origin']), list(keyed['answer']))
                for old_row, (k, row) in zip(old_whole['answer'], keyed['answer'].items(), strict=True):
                    self.assertEqual(k, 'W'+str(old_row['index']))
                    self.assertEqual(old_row['id'], check(s)['origin'][k])
                    self.assertEqual(set(row), {'text','links'})
                    self.assertEqual(old_row['text'], row['text'])
                    self.assertEqual(row['links'], [dict(result=x['result'], context=x['context'])
                                                    for x in old_row['links']])

    def test_activation_default_and_invalid_mode(self):
        h = make()
        a = Fixture()
        h.run('fiction', Q, fast_backend=a)
        h.cfg['fast']['whole'] = 'legacy'
        b = Fixture()
        h.run('fiction', Q, fast_backend=b)
        self.assertEqual(a.calls, b.calls)
        h.cfg['fast']['whole'] = 'other'
        spy = Fixture()
        with self.assertRaises(ValueError):
            h.run('fiction', Q, fast_backend=spy)
        self.assertFalse(spy.calls)

    def test_one_decision_per_kept_candidate_no_draft_or_atom_namespace(self):
        b = Keyed(dict(decisions={'W2':'unsupported','W1':'keep'}, residual='safe'),
                  edits={'local':veto('D1','U2')})
        s = run(b)
        self.assertEqual(check(s)['origin'], {'W1':'U1','W2':'D2'})
        self.assertNotIn(B, str(b.packet('whole')))
        self.assertEqual(s.answer, [dict(text=A,spans=['11#a1','11#a0'])])
        self.assertEqual(s.events[-1]['whole_rejected'], ['D2'])
        self.assertEqual(len(export.render(s,'t','s')['references']),1)
        self.assertFalse(export.verbatim_issues(s))

    def test_recovered_atom_can_be_rejected_independently(self):
        b = Keyed(dict(decisions={'W1':'unsupported','W2':'keep'}, residual='safe'),
                  edits={'local':veto('D1','U2')})
        s = run(b)
        self.assertEqual(s.answer, [dict(text=P,spans=['33#a0'])])
        self.assertEqual(s.events[-1]['whole_rejected'], ['U1'])

    def test_single_explicit_pooled_result_can_survive(self):
        b = Keyed(edits={'local':veto('D1','U1','U2')})
        s = run(b)
        self.assertEqual(check(s)['origin'], {'W1':'D2'})
        self.assertEqual(s.answer, [dict(text=P,spans=['33#a0'])])
        self.assertEqual(set(b.packet('whole')['sources']), {'S4'})

    def test_malformed_indices_old_votes_and_truncation_fail_closed(self):
        for ballot in [
            dict(decisions={'W1':'keep'}, residual='safe'),
            dict(decisions={'W1':'keep','W2':'keep','W3':'keep'}, residual='safe'),
            dict(decisions={'D1':'keep','U2':'keep'}, residual='safe'),
            dict(decisions={'W1':True,'W2':'keep'}, residual='safe'),
            dict(decisions={'W1':'keep','W2':'keep'}),
            dict(reject=[], residual_safe=True, defect=''),
        ]:
            b = Keyed(ballot)
            s = run(b)
            self.assertFalse(s.answer)
            self.assertEqual(check(s)['status'], 'invalid_whole')
            self.assertEqual(s.events[-1]['incomplete'], ['whole'])
        b = Keyed(length='whole')
        s = run(b)
        self.assertFalse(s.answer)
        self.assertEqual(check(s)['status'], 'invalid_whole')
        with self.assertRaises(ValueError):
            json.loads('{"W1":"keep","W1":"wrong"}', object_pairs_hook=_unique)

    def test_no_whole_bypass(self):
        b = Keyed(edits={'local':veto('D1','U1','U2','D2')})
        s = run(b)
        self.assertFalse(s.answer)
        self.assertNotIn('whole', b.calls)
        self.assertEqual(s.events[-1]['status'],'local_empty')
        b = Keyed(dict(decisions={'W1':'broken_link','W2':'keep'},residual='unsafe'))
        s = run(b)
        self.assertFalse(s.answer)
        self.assertEqual(check(s)['status'],'unsafe_residual')

    def test_all_drop_and_conflicting_disposition(self):
        for choices, result, status in [
                (['unsupported','uncertain'], 'empty','whole_empty'),
                (['unsupported','conflict'], 'safe','inconsistent_residual'),
                (['keep','unsupported'], 'empty','inconsistent_residual')]:
            b = Keyed(dict(decisions=dict(zip(('W1','W2'),choices)),residual=result))
            s = run(b)
            self.assertFalse(s.answer)
            self.assertEqual(check(s)['status'],status)

    def test_every_subset_and_unsafe_remainder_to_ten(self):
        for size in range(1,11):
            origin = {f'W{i}':f'D{size-i+1}' for i in range(1,size+1)}
            for flags in product(('keep','unsupported'),repeat=size):
                decisions = dict(reversed(list(zip(origin,flags))))
                expected = [i for i, f in enumerate(flags,1) if f == 'keep']
                for residual in whole.RESIDUAL:
                    vote, status = whole.resolve(origin, dict(decisions=decisions,residual=residual))
                    if expected and residual == 'safe':
                        self.assertEqual(status,'checked')
                        self.assertEqual(global_keep(list(range(1,size+1)),vote), (expected,'global_checked'))
                    else:
                        self.assertIsNone(vote)

    def test_wrong_causal_conclusion_still_needs_real_judgment(self):
        def overclaim(v):
            v['sentences'][0]['text'] = 'Quartz drove the difference between studies.'
            return v
        b = Keyed(dict(decisions={'W1':'unsupported','W2':'keep'},residual='safe'),edits={'write':overclaim})
        self.assertEqual([x['text'] for x in run(b).answer],[P])
        # Joint false approvals are still possible. This is not semantic validation.
        self.assertIn('drove', run(Keyed(edits={'write':overclaim})).answer[0]['text'])

    def test_no_numeric_resurrection(self):
        def add_total(v):
            v['sentences'][0]['text'] = 'There were 999 failures.'
            return v
        b = Keyed(edits={'write':add_total})
        s = run(b)
        self.assertEqual([x['text'] for x in s.answer],[A,B,P])
        self.assertNotIn('999', str(b.packet('whole')))

    def test_address_drift_does_not_change_the_whole_vote_space(self):
        b = Keyed()
        run(b)
        frame = b.packet('whole')
        body = [dict(index=i,id=k,**v) for i,(k,v) in enumerate(frame['answer'].items(),1)]
        with self.assertRaisesRegex(ValueError,'unexpected source'):
            whole.request(Q,body,{**frame['sources'],'S99':{}})
        bad = deepcopy(body)
        bad[-1]['index'] = 1
        with self.assertRaisesRegex(ValueError,'routing drift'):
            whole.request(Q,bad,frame['sources'])


class ReaderIsolationTests(unittest.TestCase):
    def test_distinct_failures_have_same_old_status(self):
        def mutate(kind):
            def edit(v):
                if kind == 'empty':
                    return dict(observations=[], search=[])
                for r in v['observations']:
                    r['context'] = {'repeated':r['result'][:], 'mixed':['S4' if r['result']!=['S4'] else 'S2'],
                                    'context':['S1','S1']}[kind]
                return v
            return edit
        for kind in ('empty','repeated','mixed','context'):
            b = Keyed(edits={'read':mutate(kind)})
            s = run(b)
            self.assertEqual(s.events[-1]['status'],'no_observations')
            self.assertEqual(list(b.calls), ['plan','screen','read'])
            self.assertFalse(s.answer)
            addresses = next(e for e in s.events if e['stage']=='fast_bind')['addresses']
            self.assertEqual(len(addresses), 0 if kind=='empty' else 3)
            for item in addresses:
                self.assertEqual(len(item['reports']) > 1, kind=='mixed' or (kind=='context' and item['position']>1))
                self.assertEqual(item['repeat_context'], kind=='context')
                self.assertEqual(bool(item['overlap']), kind=='repeated')

    def test_v1_legitimate_residual_and_bad_index_are_not_identical(self):
        self.assertEqual(global_keep([1],dict(reject=[1],residual_safe=True)),([], 'global_checked'))
        self.assertEqual(global_keep([1],dict(reject=[2],residual_safe=True)),([], 'bad_indices'))
        self.assertEqual(global_keep([1],dict(reject=[],residual_safe=False)),([], 'residual_unresolved'))


if __name__=='__main__':
    unittest.main()
