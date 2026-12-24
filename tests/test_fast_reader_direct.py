"""Synthetic stock reports. Exercise the real pipeline with no index, service or model."""
import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

from medharness import cli, export, fast_core as f, pipeline

ROOT = Path(__file__).resolve().parents[1]
BASE = 'c871718349dbe4b77feac127f8a0a83be2fcbf5d'
MODE = 'fast_reader_direct'
Q = 'How did crate splits compare for wrap and rope at Dock and Yard? Did their contrasts differ?'
FACETS = ['Dock crate splits by fastening', 'Yard crate splits by fastening']
DOCS = {
    'dock': ['Dock counted sealed crates during week one.',
             'At Dock, 5 of 100 wrapped and 9 of 100 roped crates split, a significant difference.',
             'The Dock recount showed more splits with wrap.'],
    'yard': ['Yard counted sealed crates during week one.',
             'At Yard, 4 of 100 wrapped and 6 of 100 roped crates split, a nonsignificant difference.'],
    'joint': ['The audit compared the wrap versus rope contrasts in week-one sealed crate splits at Dock and Yard.',
              'The audit found no significant difference between the depot contrasts.',
              'An earlier plan proposed comparing depots.',
              'A pooled average split rate was also reported.',
              'Annual pallet losses differed across depots.'],
}
EXTRA = {'annex': ['The annex checked sealed crates.', 'The annex counted fewer split crates with rope.']}


def card(facet, result, *context):
    return dict(facet=facet, result=[result], context=list(context))


A = card('F1', 'S2', 'S1')
B = card('F2', 'S5', 'S4')
X = card('F0', 'S7', 'S6')
R = card('F1', 'S3')
AD = dict(uses=['U1'], text='At Dock in week one, 5 of 100 wrapped and 9 of 100 roped sealed crates split, a significant difference.')
BD = dict(uses=['U2'], text='At Yard in week one, 4 of 100 wrapped and 6 of 100 roped sealed crates split, a nonsignificant difference.')
XD = dict(uses=['U3'], text='The audit found no significant depot difference in the wrap versus rope contrast for week-one sealed crate splits.')


def packed(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()


def user(wire):
    return json.loads(json.loads(wire)['messages'][1]['content'])


def parent():
    raw = subprocess.check_output(['git', '--no-optional-locks', '-C', str(ROOT), 'show',
                                   BASE + ':medharness/fast_core.py'])
    module = ModuleType('medharness.fast_core')
    module.__package__ = 'medharness'
    exec(compile(raw, 'parent.py', 'exec'), module.__dict__)
    return patch.dict(sys.modules, {module.__name__: module})


def trial(obs=(A,B), draft=(AD,BD), *, question=Q, facets=FACETS, mode=MODE, flag=None,
          gap=None, gap_facet='F1', supplement=(), local=None, safe=True, length=None):
    h = pipeline.Harness.__new__(pipeline.Harness)
    h.cfg = cli.load_config(ROOT / 'configs' / (mode + '.toml'))
    if flag is not None:
        h.cfg['fast']['reader_direct'] = flag
    wires, inputs = {}, []
    challenge = f.evidence.challenge

    def snapshot(s, search, cards, names):
        inputs.append(packed([search, cards, names]))
        return challenge(s, search, cards, names)

    def inventory(s, queries, tag, **kwargs):
        for i, (key, lines) in enumerate((EXTRA if s.rounds else DOCS).items(), 1):
            s.docs[key] = dict(key=key, pmid=key, pmcid=None, title=key.title(), year=None,
                               abstract='\n'.join(lines), authors=[], pub_types=[], passages={},
                               rounds={str(len(s.rounds)):1/i})
        s.rounds.append(dict(tag=tag, queries=queries))

    def backend(tag, raw):
        assert tag not in wires
        wires[tag] = raw
        if tag == 'plan':
            value = dict(facets=facets, queries=['crate splits'], min_year=None)
        elif tag == 'screen':
            value = dict(reports=['D1','D2','D3'])
        elif tag == 'read':
            search = [dict(kind=gap, facet=gap_facet, need='check counts',
                           query='crate splits annex ledger')] if gap else []
            value = dict(observations=list(obs), search=search)
        elif tag == 'supplement':
            value = dict(observations=list(supplement))
        elif tag == 'write':
            value = dict(sentences=list(draft))
        elif tag == 'local':
            value = local if local is not None else {c['id']:'ok' for c in user(raw)['cases']}
        else:
            assert tag == 'whole'
            value = dict(decisions={k:'keep' for k in user(raw)['answer']},
                         residual='safe' if safe else 'unsafe')
        return dict(value=value, prompt=400, completion=json.loads(raw)['max_tokens'],
                    finish='length' if tag == length else 'stop')

    h.retrieve = inventory
    with patch.object(f.evidence, 'challenge', snapshot):
        state = h.run('warehouse', question, fast_backend=backend)
    return state.events[-1], wires, export.render(state, 'team', 'fixture'), inputs, state.events


class DirectTests(unittest.TestCase):
    def test_parent_parity_and_exact_first_read_delta(self):
        definition = '\n'.join(t[2:] for t in (ROOT/'docs/fast_reader_direct/PLAN.md').read_text().splitlines()
                               if t.startswith('> '))
        self.assertEqual(f.READ_DIRECT, f.READ_POINTERS + '\n' + definition)
        for gap in (None, 'missing'):
            with parent():
                _, old, original, inputs, _ = trial(mode='fast_r2', gap=gap)
            for mode, flag in [('fast_r2',None), (MODE,False)]:
                self.assertEqual(trial(mode=mode,flag=flag,gap=gap)[1:4], (old, original, inputs))
            end, new, out, check, _ = trial(gap=gap)
            self.assertEqual((out,check), (original,inputs))
            self.assertEqual(list(old), list(new))
            self.assertEqual([k for k in new if new[k] != old[k]], ['read'])
            expected = json.loads(old['read'])
            expected['messages'][0]['content'] = f.READ_DIRECT + '\nReturn at most eight observations. ' + f.GAP
            props = expected['response_format']['json_schema']['schema']['properties']
            props['observations']['items']['properties']['facet']['enum'].append('F0')
            self.assertEqual(packed(expected), new['read'])
            self.assertEqual(end['reserved'], 3584 if gap else 2944)
            self.assertEqual(end['attempts'], 7 if gap else 6)

    def test_direct_role_keeps_precise_links_and_real_export(self):
        end, wires, out, _, _ = trial([A,B,X], [AD,BD,XD])
        self.assertEqual(end['delivered'], ['D1','D2','D3'])
        read, write = user(wires['read']), user(wires['write'])
        self.assertNotIn('F0', read['facets'])
        self.assertEqual(write['facets'], dict(F1=FACETS[0], F2=FACETS[1], F0='Question-level comparison'))
        self.assertEqual(write['observations'][-1], dict(id='U3', **X))
        self.assertEqual(set(write['sources']), {'S1','S2','S4','S5','S6','S7'})
        self.assertEqual(user(wires['local'])['cases'][0]['links'],
                         [dict(unit='U3',result=['S7'],context=['S6'])])
        self.assertEqual(user(wires['whole'])['answer']['W3']['links'],
                         [dict(result=['S7'],context=['S6'])])
        self.assertEqual(out['sentences'][2]['sentence3']['supported_citations'], ['3'])
        self.assertEqual(out['references'][2]['ref_excerpt'], ' ... '.join(DOCS['joint'][1::-1]))
        for key in ('local','whole'):
            self.assertNotIn(b'F0', wires[key])
            self.assertNotIn(b'Question-level comparison', wires[key])

    def test_relative_order_and_private_label(self):
        for i in range(3):
            obs = [B,A]
            obs.insert(i, X)
            end, wires, _, _, events = trial(obs, length='write')
            expected = [dict(id=f'U{j}', **c) for j,c in enumerate(obs,1)]
            self.assertEqual(end['cards'], expected)
            self.assertEqual(user(wires['write'])['observations'], expected)
            self.assertEqual(next(e for e in events if e['stage']=='fast_read')['result']['observations'], obs)

    def test_multiple_direct_all_removed_before_binding(self):
        swapped = [dict(BD, uses=['U1']), dict(AD, uses=['U2'])]
        _, base, row, check, _ = trial([B,A], swapped, gap='missing')
        self.assertEqual(len(row['sentences']), 2)
        for other in (X, card('F0','S9'), card('F0','S7','S1')):
            obs = [B,X,A,other]
            end, wires, out, inputs, events = trial(obs, swapped, gap='missing')
            bind = next(e for e in events if e['stage']=='fast_bind')
            self.assertEqual(bind['dropped'], [[2,'multiple_direct'],[4,'multiple_direct']])
            self.assertEqual([a['position'] for a in bind['addresses']], [1,2,3,4])
            self.assertEqual([u['facet'] for u in end['cards']], ['F2','F1'])
            self.assertEqual((wires, out, inputs), (base, row, check))
        self.assertEqual(trial([X,X])[0]['status'], 'no_observations')

    def test_direct_obeys_same_report_and_overlap_rules(self):
        for bad in [card('F0','S7','S1'), dict(X,result=['S2','S7']), dict(X,result=['S7','S7'])]:
            end, wires, _, _, events = trial([A,bad,B])
            self.assertEqual(end['cards'], [dict(id='U1',**A),dict(id='U2',**B)])
            self.assertEqual(next(e for e in events if e['stage']=='fast_bind')['dropped'],
                             [[2,'mixed_or_repeated']])
            self.assertNotIn('F0', user(wires['write'])['facets'])
        raw = card('F0','S7','S7','S6')
        end, _, _, _, events = trial([A,B,raw], [AD,BD,XD])
        self.assertEqual(end['cards'][2], dict(id='U3',**X))
        self.assertEqual(next(e for e in events if e['stage']=='fast_bind')['normalized'], [3])
        self.assertEqual(next(e for e in events if e['stage']=='fast_read')['result']['observations'][2], raw)

    def test_challenge_never_sees_direct_or_overlap_rescue(self):
        rescued = card('F1','S3','S3')
        for ordinary, gap, reason in [([A,B], 'conflict', 'missing_conflict_sides'),
                                      ([A,B,R], 'conflict', 'conflict'),
                                      ([A,B,rescued], 'conflict', 'missing_conflict_sides'),
                                      ([A,B], 'missing', 'missing')]:
            before, old, _, old_inputs, _ = trial(ordinary, gap=gap)
            after, new, _, new_inputs, _ = trial([*ordinary,X], gap=gap)
            self.assertEqual((before['challenge'],after['challenge']), (reason,reason))
            self.assertEqual(new_inputs, old_inputs)
            self.assertNotIn(b'F0', new_inputs[0])
            self.assertEqual(before['attempts'], after['attempts'])
            if reason == 'missing_conflict_sides':
                self.assertNotIn('supplement', new)
            else:
                self.assertEqual(old['supplement'], new['supplement'])
                self.assertNotIn(b'F0', new['supplement'])
            if rescued in ordinary:
                self.assertEqual(len(json.loads(new_inputs[0])[1]), 2)
                self.assertEqual(len(after['cards']), 4)

    def test_never_in_search_or_supplement(self):
        end, wires, _, _, _ = trial([A,B,X], gap='missing', gap_facet='F0')
        self.assertEqual((end['status'], end['incomplete']), ('no_observations',['read']))
        self.assertEqual(list(wires)[-1], 'read')
        end, wires, _, _, _ = trial(gap='missing', supplement=[card('F0','S12','S11')])
        self.assertEqual(end['incomplete'], ['supplement'])
        self.assertEqual(end['delivered'], ['D1','D2'])
        self.assertNotIn('F0', user(wires['write'])['facets'])
        self.assertEqual(user(wires['supplement'])['facets'], user(wires['read'])['facets'])

    def test_capacity_ordinary_or_direct_and_two_supplemental(self):
        # Structural saturation only. Stop before composing from artificial, full slots.
        all_facets = [f'Bay {i}' for i in range(1,7)]
        regular = [card(f'F{i%6+1}',f'S{i+1}') for i in range(8)]
        extra = [card('F1','S11'),card('F6','S12')]
        for rows in [regular, regular[:6] + [X,regular[7]]]:
            end, wires, _, _, ev = trial(rows, facets=all_facets, gap='missing',
                                         supplement=extra, length='write')
            self.assertEqual(len(end['cards']), 10)
            self.assertEqual([r['facet'] for r in end['cards']], [r['facet'] for r in rows+extra])
            self.assertEqual([e['line_budget'] for e in ev if e['stage']=='fast_window'], [18500,11500])
            for tag, num, cap in [('read',8,1088),('supplement',2,640)]:
                body = json.loads(wires[tag])
                arr = body['response_format']['json_schema']['schema']['properties']['observations']
                fields = arr['items']['properties']
                self.assertEqual((body['max_tokens'],arr['maxItems']), (cap,num))
                self.assertEqual(fields['facet']['enum'], ['F1','F2','F3','F4','F5','F6'] +
                                 (['F0'] if tag == 'read' else []))
                self.assertEqual([(fields[k]['minItems'],fields[k]['maxItems']) for k in
                                  ['result','context']], [(1,3),(0,3)])
        for bad in [regular+[X], [dict(X, result=['S7']*4)], [dict(X, context=['S6']*4)],
                    [dict(X, result=[])], [card('F0','S999')], [dict(X, approved=True)]]:
            end, wires, _, _, _ = trial(bad, facets=all_facets)
            self.assertEqual((end['status'],end['incomplete']), ('no_observations',['read']))
            self.assertEqual(list(wires)[-1], 'read')

    def test_no_quota_with_existing_facet_or_component_question(self):
        for obs, rows, facets, q in [([A],[AD],[FACETS[0]],'What was counted at Dock?'),
                                    ([A,B,dict(X,facet='F3')],[AD,BD,XD],
                                     FACETS+['Depot contrast'],Q)]:
            end, wires, _, _, _ = trial(obs, rows, facets=facets, question=q)
            self.assertEqual(end['challenge'], 'none')
            self.assertEqual(len(end['delivered']),len(rows))
            self.assertNotIn('F0', user(wires['write'])['facets'])
        description = dict(uses=['U1','U2'],text='Wrapped sealed crates split less often than roped ones in week one at Dock and Yard.')
        docs = dict(DOCS, joint=['The depot comparison was only planned.'])
        with patch.dict(DOCS, docs):
            _, wires, out, _, _ = trial([A,B], [AD,BD,description])
        self.assertEqual(out['sentences'][2]['sentence3']['supported_citations'], ['1','2'])
        self.assertNotIn('S7', user(wires['write'])['sources'])

    def test_repeated_path_is_not_new_evidence(self):
        same = dict(X, facet='F1')
        _, before, original, _, _ = trial([A,B,same], [AD,BD,XD])
        end, after, out, _, _ = trial([A,B,same,X], [AD,BD,XD])
        self.assertEqual(len(end['cards']),4)  # Parent dedup includes facet.
        self.assertEqual(user(before['write'])['sources'], user(after['write'])['sources'])
        self.assertEqual((after['local'],after['whole'],out), (before['local'],before['whole'],original))

    def test_tag_is_not_a_verdict(self):
        # Plans, pooled means and unrelated annual losses all have valid addresses.
        for line in ['S8','S9','S10']:
            obs = [A,B,card('F0',line)]
            rows = [AD,BD,dict(XD,text='The depot effects on crate splits were equivalent.')]
            votes = dict(D1='ok', D2='ok', D3='missing')
            end, wires, _, _, _ = trial(obs,rows,local=votes)
            self.assertEqual(end['delivered'], ['D1','D2'])
            self.assertEqual(list(user(wires['whole'])['answer']), ['W1','W2'])
            self.assertEqual(user(wires['local'])['cases'][0]['links'],
                             [dict(unit='U3',result=[line],context=[])])
            # Injecting two false approvals still exposes the semantic error.
            self.assertIn('D3',trial(obs,rows)[0]['delivered'])

    def test_limits_and_original_gates(self):
        for mode, flag in [('fast_v3',True),(MODE,1)]:
            with self.assertRaisesRegex(ValueError, 'requires Fast R2'):
                trial(mode=mode,flag=flag)
        for gap, caps in [(None,[288,224,1088,832,320,192]),
                          ('missing',[288,224,1088,640,832,320,192])]:
            end, wires, _, _, _ = trial([A,B,X], [AD,BD,XD], gap=gap)
            self.assertEqual([json.loads(w)['max_tokens'] for w in wires.values()],caps)
            self.assertEqual((end['reserved'],end['attempts']), (sum(caps),len(caps)))
        self.assertEqual(trial([X],[dict(XD,uses=['U1'],text='There were 999 crates.')])[0]['status'],
                         'static_empty')
        for kw, reason in [(dict(length='read'),'no_observations'), (dict(length='write'),'invalid_write'),
                           (dict(local={'D1':'ok'}),'invalid_local'), (dict(safe=False),'unsafe_residual')]:
            end, _, out, _, _ = trial([A,B,X],[AD,BD,XD],**kw)
            self.assertEqual((end['status'],out['sentences']), (reason,[]))
            self.assertFalse(end['atomic_fallback'])

    def test_relabel_only_cost_and_downstream_identity(self):
        _, old, original, _, _ = trial([A,B,dict(X,facet='F1')], [AD,BD,XD], mode='fast_r2')
        _, new, out, _, _ = trial([A,B,X], [AD,BD,XD])
        self.assertEqual([k for k in old if old[k] != new[k]], ['read','write'])
        self.assertEqual(len(new['read']) - len(old['read']), 483)
        expected = json.loads(old['write'])
        writer = user(old['write'])
        writer['observations'][2]['facet'] = 'F0'
        writer['facets']['F0'] = 'Question-level comparison'
        expected['messages'][1]['content'] = packed(writer).decode()
        self.assertEqual(new['write'], packed(expected))
        self.assertEqual(len(new['write']) - len(old['write']), 37)
        self.assertEqual(out, original)

    def test_no_trimming_to_fit(self):
        base = json.loads(trial(mode='fast_r2')[1]['read'])
        headroom = 32768 - 2048 - 1088 - sum(len(m['content'].encode()) for m in base['messages'])
        question = Q + ' ' * headroom
        self.assertEqual(list(trial(question=question,mode='fast_r2',length='read')[1])[-1], 'read')
        end, wires, out, _, _ = trial(question=question)
        self.assertEqual((end['status'],list(wires),out['sentences']),
                         ('read_context_bound',['plan','screen'],[]))
