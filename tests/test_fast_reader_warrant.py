"""Synthetic inventory only. Verify wires and routing, never infer model behavior."""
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
QUESTION = 'How did crate splits compare with wrap versus rope at Dock and Yard? Did the contrasts differ?'
FACETS = ['Dock crate splits by fastening', 'Yard crate splits by fastening']
DOCS = {
    'dock': ['Dock checked sealed crates during week one.',
             'At Dock, 4 of 100 wrapped and 7 of 100 roped crates split.',
             'The Dock difference was not statistically significant.',
             'Dock planned to compare the depots.',
             'Dock also lost more loose pallets.'],
    'yard': ['Yard checked sealed crates during week one.',
             'At Yard, 9 of 100 wrapped and 5 of 100 roped crates split.'],
    'joint': ['The audit compared the wrap versus rope contrast in week-one sealed crate splits at Dock and Yard.',
              'The audit found no statistically significant difference between the depot contrasts.'],
}


def obs(facet, result, *context):
    return dict(facet=facet, result=result, context=list(context))


DOCK = obs('F1', ['S2','S3'], 'S1')
YARD = obs('F2', ['S7'], 'S6')
JOINT = obs('F1', ['S9'], 'S8')
A = dict(uses=['U1'], text='At Dock in week one, 4 of 100 wrapped and 7 of 100 roped sealed crates split, a nonsignificant difference.')
B = dict(uses=['U2'], text='At Yard in week one, 9 of 100 wrapped and 5 of 100 roped sealed crates split.')
C = dict(uses=['U3'], text='The audit found no significant depot difference in the wrap versus rope contrast for week-one sealed crate splits.')
D = dict(uses=['U1','U2'], text='Week-one sealed crate splits were lower with wrap than rope at Dock but higher at Yard.')


def payload(wire):
    return json.loads(json.loads(wire)['messages'][1]['content'])


def parent():
    src = subprocess.check_output(['git', '--no-optional-locks', '-C', str(ROOT), 'show',
                                   BASE + ':medharness/fast_core.py'])
    mod = ModuleType('medharness.fast_core')
    mod.__package__ = 'medharness'
    exec(compile(src, 'parent.py', 'exec'), mod.__dict__)
    return patch.dict(sys.modules, {mod.__name__: mod})


def run(cards=(DOCK,YARD,JOINT), rows=(A,B,C), *, config='fast_reader_warrant', flag=None,
        docs=DOCS, question=QUESTION, gap=None, length=None, local=None, safe=True):
    h = pipeline.Harness.__new__(pipeline.Harness)
    h.cfg = cli.load_config(ROOT / 'configs' / (config + '.toml'))
    if flag is not None:
        h.cfg['fast']['reader_warrant'] = flag
    wires = {}

    def inventory(s, queries, tag, **kw):
        records = docs if not s.rounds else {'extra':['The annex counted loose crates separately.']}
        for i, (key, lines) in enumerate(records.items(), 1):
            s.docs[key] = dict(key=key, pmid=key, pmcid=None, title=key.title(), year=None,
                               authors=[], pub_types=[], abstract='\n'.join(lines), passages={},
                               rounds={str(len(s.rounds)):1/i})
        s.rounds.append(dict(tag=tag, queries=queries))

    def backend(tag, raw):
        assert tag not in wires
        wires[tag] = raw
        if tag == 'plan':
            value = dict(queries=['crate splits'], facets=FACETS, min_year=None)
        elif tag == 'screen':
            value = dict(reports=['D1','D2','D3'])
        elif tag == 'read':
            search = [dict(kind=gap, facet='F1', need='check other counts',
                           query='crate splits annex ledger')] if gap else []
            value = dict(observations=list(cards), search=search)
        elif tag == 'supplement':
            value = dict(observations=[])
        elif tag == 'write':
            value = dict(sentences=list(rows))
        elif tag == 'local':
            value = local if local is not None else {r['id']:'ok' for r in payload(raw)['cases']}
        else:
            assert tag == 'whole'
            value = dict(decisions={k:'keep' for k in payload(raw)['answer']},
                         residual='safe' if safe else 'unsafe')
        return dict(value=value, finish='length' if tag == length else 'stop',
                    prompt=400, completion=json.loads(raw)['max_tokens'])

    h.retrieve = inventory
    s = h.run('warehouse', question, fast_backend=backend)
    return s.events[-1], wires, export.render(s, 'warehouse', 'cpu')


class WarrantTests(unittest.TestCase):
    def test_exact_control_and_initial_system_only(self):
        for gap in (None, 'missing'):
            with parent():
                _, old, original = run(config='fast_r2', gap=gap)
            self.assertEqual(run(config='fast_r2', gap=gap)[1:], (old, original))
            self.assertEqual(run(flag=False, gap=gap)[1:], (old, original))
            end, wires, row = run(gap=gap)
            self.assertEqual(row, original)
            self.assertEqual(list(wires), list(old))
            self.assertEqual([k for k in old if wires[k] != old[k]], ['read'])
            expected = json.loads(old['read'])
            self.assertEqual(expected['messages'][0]['content'],
                             f.READ_POINTERS + '\nReturn at most eight observations. ' + f.GAP)
            expected['messages'][0]['content'] = f.READ_WARRANT + '\nReturn at most eight observations. ' + f.GAP
            self.assertEqual(wires['read'], json.dumps(expected, ensure_ascii=False, separators=(',',':')).encode())
            self.assertEqual(end['reserved'], 3584 if gap else 2944)
            self.assertEqual(end['attempts'], 7 if gap else 6)
            if gap:
                self.assertEqual(json.loads(wires['supplement'])['max_tokens'], 640)
                self.assertNotIn(f.READ_WARRANT, json.loads(wires['supplement'])['messages'][0]['content'])

    def test_direct_test_keeps_own_definitions_and_both_original_estimates(self):
        end, wires, out = run()
        self.assertEqual(end['delivered'], ['D1','D2','D3'])
        reader, writer = payload(wires['read']), payload(wires['write'])
        self.assertEqual(reader['question'], QUESTION)
        self.assertEqual(list(reader['facets'].values()), FACETS)
        self.assertEqual(writer['observations'], [dict(id=f'U{i}', **o)
                         for i,o in enumerate([DOCK,YARD,JOINT],1)])
        self.assertEqual(set(writer['sources']), {'S1','S2','S3','S6','S7','S8','S9'})
        self.assertEqual([x['supported_citations'] for s in out['sentences'] for x in s.values()],
                         [['1'],['2'],['3']])
        self.assertEqual(out['references'][2]['ref_excerpt'], ' ... '.join(DOCS['joint'][::-1]))
        self.assertIn(DOCS['dock'][2], out['references'][0]['ref_excerpt'])

    def test_separate_reports_different_facets_no_joint_test(self):
        docs = dict(DOCS, joint=['An audit was planned.'])
        end, wires, out = run([DOCK,YARD], [A,B,D], docs=docs)
        self.assertEqual(end['delivered'], ['D1','D2','D3'])
        self.assertEqual(out['sentences'][2]['sentence3']['supported_citations'], ['1','2'])
        links = payload(wires['local'])['cases'][0]['links']
        self.assertEqual(links, [dict(unit='U1', result=['S2','S3'], context=['S1']),
                                 dict(unit='U2', result=['S7'], context=['S6'])])
        self.assertNotIn('S8', payload(wires['write'])['sources'])

    def test_one_report_only_no_relation_required(self):
        end, wires, out = run([DOCK], [A], question='What did Dock report about crate splits?')
        self.assertEqual(end['delivered'], ['D1'])
        self.assertEqual(end['challenge'], 'none')
        self.assertEqual(list(payload(wires['whole'])['answer']), ['W1'])
        self.assertEqual(out['references'][0]['record_id'], 'PMID: dock')

    def test_no_unrelated_or_cross_report_inheritance(self):
        mixed = obs('F1', ['S2','S7'])
        crossed = obs('F1', ['S2'], 'S6')
        end, wires, _ = run([mixed, crossed, DOCK], [A], question='What was observed at Dock?')
        self.assertEqual(end['cards'], [dict(id='U1', **DOCK)])
        self.assertEqual(set(payload(wires['write'])['sources']), {'S1','S2','S3'})
        self.assertEqual(end['delivered'], ['D1'])

    def test_semantic_errors_still_need_review(self):
        # Incorrect selections can be well formed. Rejection is injected, not predicted.
        planned = obs('F1', ['S4'])
        unrelated = obs('F1', ['S2','S5'])
        shifted = dict(DOCS, yard=['Yard counted annual losses per pallet.', 'Yard losses increased.'])
        for cards, docs, bad in [
            ([DOCK, planned], DOCS, dict(uses=['U2'], text='Dock demonstrated a depot difference.')),
            ([DOCK, unrelated], DOCS, dict(uses=['U2'], text='Loose pallet losses explain the split rates.')),
            ([DOCK, YARD], DOCS, dict(D, text='The opposite directions prove an interaction.')),
            ([DOCK, YARD], DOCS, dict(D, text='The depots proved equivalent.')),
            ([DOCK, YARD], shifted, dict(D, text='The weekly crate split contrast was larger at Yard.')),
        ]:
            end, wires, out = run(cards, [A,bad], docs=docs, local={'D1':'ok','D2':'wrong'})
            self.assertEqual(end['delivered'], ['D1'])
            self.assertEqual(list(payload(wires['whole'])['answer']), ['W1'])
            self.assertEqual(len(out['sentences']), 1)
            self.assertEqual(run(cards, [A,bad], docs=docs)[0]['delivered'], ['D1','D2'])

    def test_challenge_is_not_redefined_by_relevance(self):
        split, wires, _ = run([DOCK,YARD], [A,B], gap='conflict')
        self.assertEqual(split['challenge'], 'missing_conflict_sides')
        self.assertNotIn('supplement', wires)
        # Deliberately mislabeled counterexample. A wrong facet can enable another read.
        shared, wires, _ = run([DOCK,dict(YARD, facet='F1')], [A,B], gap='conflict')
        self.assertEqual(shared['challenge'], 'conflict')
        self.assertIn('supplement', wires)
        self.assertEqual(shared['attempts'], 7)

    def test_at_capacity_a_restatement_can_displace_a_side(self):
        bays = [f'Dock bay {i} had fewer split crates with wrap than rope.' for i in range(1,6)]
        docs = dict(DOCS, dock=DOCS['dock'][:3] + bays,
                    joint=DOCS['joint'] + ['The same test detected no significant depot difference.'])
        dock = [DOCK] + [obs('F1', [f'S{i}'], 'S1') for i in range(4,9)]
        common = dock + [obs('F1', ['S12'], 'S11')]
        yard = obs('F2', ['S10'], 'S9')
        repeat = obs('F1', ['S13'], 'S11')
        # Two supplied pointer sets, not a measured change. Stop at Writer exposure.
        visible = []
        for last in (yard, repeat):
            end, wires, _ = run(common + [last], docs=docs, length='write')
            self.assertEqual(len(end['cards']), 8)
            self.assertEqual(json.loads(wires['read'])['max_tokens'], 1088)
            self.assertEqual(list(wires)[-1], 'write')
            visible.append(set(payload(wires['write'])['sources']))
        self.assertEqual(visible[0] - visible[1], {'S9','S10'})
        self.assertEqual(visible[1] - visible[0], {'S13'})

    def test_read_bounds(self):
        for cards in [[DOCK]*9, [obs('F3',['S1'])], [obs('F1',['S90'])],
                      [dict(DOCK, test='joint')], [obs('F1',['S1','S2','S3','S4'])],
                      [obs('F1',['S1'],'S2','S3','S4','S5')]]:
            end, wires, out = run(cards)
            self.assertEqual((end['incomplete'], end['status']), (['read'], 'no_observations'))
            self.assertEqual((list(wires)[-1], out['sentences']), ('read', []))

    def test_added_instruction_can_block_a_near_limit_input(self):
        raw = json.loads(run(config='fast_r2')[1]['read'])
        old_size = sum(len(m['content'].encode()) for m in raw['messages'])
        q = QUESTION + ' ' * (32768 - 1088 - 2048 - old_size)
        _, old, _ = run(config='fast_r2', question=q, length='read')
        self.assertEqual(list(old)[-1], 'read')
        end, wires, out = run(question=q)
        self.assertEqual(end['status'], 'read_context_bound')
        self.assertEqual(list(wires), ['plan', 'screen'])
        self.assertEqual(out['sentences'], [])

    def test_gates_and_config(self):
        with self.assertRaisesRegex(ValueError, 'requires Fast R2'):
            run(config='fast_v3', flag=True)
        self.assertEqual(run(length='read')[0]['status'], 'no_observations')
        self.assertEqual(run(rows=[dict(A, text='Dock lost 999 crates.')])[0]['status'], 'static_empty')
        self.assertEqual(run(local={'D1':'ok'})[0]['status'], 'invalid_local')
        self.assertEqual(run(safe=False)[0]['status'], 'unsafe_residual')
