"""Synthetic Fast v6. Capture at the actual Harness wire and export boundaries."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from medharness import cli, export, fast_core
from test_fast_core import A, B, P, Q, REPORTS, gap, veto
from test_fast_reader_overlap import candidate as control, overlap, stage
from test_fast_whole import Keyed, harness

CONFIG = Path(__file__).resolve().parents[1]/'configs/fast_v6.toml'


def raw(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def trial(mock, *, reports=None, **options):
    h = harness()
    h.cfg['fast'] = cli.load_config(CONFIG)['fast']
    h.cfg['fast'].update(options)
    if reports is not None:
        h.pubmed.search.side_effect = lambda *_: reports
    return h.run('fixture', Q, fast_backend=mock)


def answer(text, *uses):
    return lambda _: dict(sentences=[dict(text=text, uses=list(uses))])


def first(**changes):
    def edit(reply):
        reply['observations'][0].update(changes)
        return reply
    return edit


class WithoutText(unittest.TestCase):
    def identical_except_write(self, old, new):
        self.assertEqual(list(old.wires), list(new.wires))
        self.assertEqual([t for t in old.wires if old.wires[t] != new.wires[t]], ['write'])
        expected = json.loads(old.wires['write'])
        body = json.loads(expected['messages'][1]['content'])
        for card in body['observations']:
            del card['text']
        expected['messages'][1]['content'] = raw(body).decode()
        self.assertEqual(raw(expected), new.wires['write'])
        self.assertEqual(new.calls['write']['messages'][0]['content'], fast_core.WRITE)
        self.assertTrue(all('text' in r for r in body['sources'].values()))

    def test_fixed_draft_wires_and_export_with_or_without_gap(self):
        for lead in (None, gap()):
            a, b, c = [Keyed(gap=lead, edits={'read':overlap}, maximum=True) for _ in range(3)]
            before, off, on = control(a), trial(b, writer_input='full'), trial(c)
            self.assertEqual(a.wires, b.wires)
            self.identical_except_write(a, c)
            self.assertEqual(before.answer, off.answer)
            self.assertEqual(before.events[-1]['cards'], on.events[-1]['cards'])
            self.assertEqual(raw(export.render(before,'t','s')),raw(export.render(on,'t','s')))
            self.assertEqual(on.events[-1]['reserved'], 3584 if lead else 2944)
            self.assertEqual(on.events[-1]['attempts'], 7 if lead else 6)
            self.assertTrue(on.answer)

    def test_only_reader_sentence_hidden_but_not_destroyed(self):
        marker = 'A "text": Ω, with no effect.'
        a = Keyed()
        b = Keyed(edits={'read':first(text=marker)})
        trial(a)
        s = trial(b)
        self.assertEqual(a.wires['write'], b.wires['write'])
        self.assertNotIn(marker, str(b.packet('write')))
        self.assertEqual(s.events[-1]['cards'][0]['text'],marker)
        self.assertEqual(next(x['text'] for x in b.packet('local')['cases'] if x['id']=='U1'),marker)

    def test_every_retained_role_affects_request(self):
        a = Keyed()
        trial(a)
        for changes in (dict(facet='F2'),dict(comparison='Control only'),dict(outcome='incidence'),
                        dict(result=['S2','S1'],context=[])):
            with self.subTest(changes=changes):
                b = Keyed(edits={'read':first(**changes)})
                trial(b)
                self.assertNotEqual(a.wires['write'], b.wires['write'])
                self.assertEqual(a.packet('write')['sources'], b.packet('write')['sources'])
                self.assertEqual(list(b.packet('write')['observations'][0]),
                                 ['id','facet','outcome','comparison','result','context'])

    def test_remove_member_only_even_when_strings_collide(self):
        marker = 'Quoted "text": μ seal \\ group.'
        rows = deepcopy(REPORTS)
        rows[0]['abstract'] = rows[0]['abstract'].replace(A, marker)
        def reorder(reply):
            row=reply['observations'][0]
            row.update(text=marker, comparison=marker)
            reply['observations'][0]=dict(reversed(list(row.items())))
            return reply
        a, b = [Keyed(edits={'read':reorder}) for _ in range(2)]
        trial(a, reports=rows, writer_input='full')
        trial(b, reports=rows)
        self.identical_except_write(a,b)
        data=b.packet('write')
        self.assertEqual(data['sources']['S2']['text'],marker)
        self.assertEqual(data['observations'][0]['comparison'],marker)

    def test_identical_paths_with_and_without_distinct_navigation(self):
        for comparison in ('Copper only','Quartz vs Copper'):
            def split(v):
                cards=v['observations']
                cards.insert(1,dict(cards[0], text='The Copper rate was 20%.', comparison=comparison))
                return v
            b=Keyed(edits={'read':split, 'write':answer(A,'U1','U2')})
            s=trial(b)
            u,v=b.packet('write')['observations'][:2]
            self.assertEqual((u['id'],v['id']),('U1','U2'))
            self.assertEqual(dict(u,id='U2')==v,comparison=='Quartz vs Copper')
            self.assertEqual(u['result']+u['context'],v['result']+v['context'])
            self.assertEqual(s.answer,[dict(text=A,spans=['11#a1','11#a0'])])

    def test_unsupported_retained_label_cannot_supply_a_number(self):
        invented='The rate was 817% on Copper.'
        b=Keyed(edits={'read':first(outcome=invented), 'write':answer(invented,'U1')})
        s=trial(b)
        self.assertEqual(b.packet('write')['observations'][0]['outcome'], invented)
        self.assertEqual(stage(s,'static')['flags'],{'D1':['unlocated_number']})
        self.assertEqual([r['id'] for r in b.packet('local')['cases']], ['U1'])
        self.assertEqual(s.answer,[dict(text=A,spans=['11#a1','11#a0'])])

    def test_other_report_not_authorized_by_a_navigation_label(self):
        b=Keyed(edits={'read':first(comparison=B), 'write':answer(B,'U1'), 'local':veto('U1')})
        s=trial(b)
        self.assertEqual(stage(s,'static')['flags']['D1'],['unlocated_number'])
        self.assertEqual(set(b.packet('local')['sources']),{'S1','S2'})
        self.assertFalse(s.answer)
        self.assertNotIn('whole', b.wires)

    def test_standalone_alternative_requires_both_checks(self):
        for reject in ('local','whole','neither'):
            ballot = dict(decisions={'W1':'unsupported'},residual='empty') if reject=='whole' else None
            edits = {'write':answer('The two materials had identical rates.','U1'),
                     'local':veto('D1','U1') if reject=='local' else veto('D1')}
            b=Keyed(ballot,edits=edits)
            s=trial(b)
            self.assertEqual(bool(s.answer),reject=='neither')
            if reject!='local':
                self.assertEqual(b.packet('whole')['answer']['W1']['text'], A)
            else:
                self.assertNotIn('whole', b.wires)

    def test_invalid_and_truncated_drafts_preserve_entire_fallback(self):
        for kwargs in (dict(length='write'),dict(edits={'write':answer('No.','U99')})):
            a,b=Keyed(**kwargs),Keyed(**kwargs)
            old, new=control(a),trial(b)
            self.identical_except_write(a,b)
            self.assertEqual(new.answer, old.answer)
            self.assertEqual([r['text'] for r in new.answer],[A,B,P])
            self.assertEqual(new.events[-1]['incomplete'],['write'])
        for stage_name in ('local','whole'):
            b=Keyed(length=stage_name)
            self.assertFalse(trial(b).answer)

    def test_pooled_null_preserved_without_a_second_paper(self):
        b=Keyed(edits={'write':answer(P,'U3')})
        s=trial(b)
        self.assertEqual(s.answer,[dict(text=P,spans=['33#a0'])])
        self.assertEqual(list(b.packet('whole')['sources']),['S4'])

    def test_counterexample_omission_and_double_false_approval(self):
        # Navigation labels are still fallible. These mock approvals demonstrate reachability only.
        wrong='Copper reduced seal failures to 12% versus 20% with Quartz.'
        b=Keyed(edits={'read':first(comparison='Copper over Quartz'), 'write':answer(wrong,'U1')})
        s=trial(b)
        self.assertEqual(stage(s,'static')['omitted'],['U2','U3'])
        self.assertEqual(export.render(s,'t','s')['sentences'][0]['sentence1']['text'],wrong)

    def test_invalid_options_stop_before_model(self):
        for opts in (dict(writer_input='addresses'),dict(reader_overlap='reject'),dict(whole='legacy')):
            b=Keyed()
            with self.assertRaises(ValueError):
                trial(b, **opts)
            self.assertFalse(b.wires)
