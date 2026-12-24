"""Offline inventory only. Actual Harness.run, validation, routing and export."""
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
FACETS = ['Harbor pallets', 'Harbor uncertainty', 'Depot pallets', 'Annex returns']
REPORTS = {
    'harbor': ['Harbor counted 18 pallets on Monday and 15 on Friday.',
               'The Harbor pallet counts were estimates within one pallet.',
               'Harbor counted only sealed stock.'],
    'depot': ['Depot counted 20 sealed pallets on Monday and 16 on Friday.'],
    'annex': ['Annex returns fell from 8 to 3 cartons.'],
}
A = dict(role='result', uses=['U1', 'U2'],
         text='Harbor estimated 18 sealed pallets on Monday and 15 on Friday, within one pallet.')
B = dict(role='result', uses=['U3'], text=REPORTS['depot'][0])
C = dict(role='result', uses=['U4'], text=REPORTS['annex'][0])
AB = dict(role='relation', uses=['U1', 'U2', 'U3'],
          text='From Monday to Friday, sealed pallet counts fell at Harbor (estimated) and Depot.')
AC = dict(role='relation', uses=['U1', 'U4'],
          text='Both Harbor and Annex reported fewer sealed pallets.')


def inventory(s, queries, tag, **kw):
    docs = REPORTS if not s.rounds else {'store': ['Store counted 10 sealed pallets.']}
    for i, (k, lines) in enumerate(docs.items(), 1):
        s.docs[k] = dict(key=k, pmid=k, pmcid=None, title=k.title(), year=None, authors=[],
                         pub_types=[], abstract='\n'.join(lines), passages={}, rounds={str(len(s.rounds)): 1/i})
    s.rounds.append(dict(queries=queries, tag=tag))


def flat(rows):
    return [dict(uses=r['uses'], text=r['text']) for r in rows]


def payload(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


def trial(rows=(A, B, AB), *, mode='fast_r2_pair', override=None, same=False, gap=False,
          length=None, local=None, drop=(), residual='safe', omit_whole=False):
    h = pipeline.Harness.__new__(pipeline.Harness)
    h.cfg = cli.load_config(ROOT / 'configs' / (mode + '.toml'))
    if override is not None:
        h.cfg['fast']['writer_pair'] = override
    h.retrieve = inventory
    wires = {}

    def backend(stage, raw):
        assert stage not in wires
        wires[stage] = raw
        if stage == 'plan':
            value = dict(queries=['count pallets'], facets=FACETS, min_year=None)
        elif stage == 'screen':
            value = dict(reports=['D1', 'D2', 'D3'])
        elif stage in ('read', 'supplement'):
            paths = [(1, 3), (2,), (4,), (5,)] if stage == 'read' else [(6,)]
            obs = [dict(facet='F1' if same else f'F{i}', result=[f'S{path[0]}'],
                        context=[f'S{j}' for j in path[1:]]) for i, path in enumerate(paths, 1)]
            value = dict(observations=obs)
            if stage == 'read':
                value['search'] = [dict(kind='missing', facet='F1', need='Store inventory',
                                        query='store pallets warehouse')] if gap else []
        elif stage == 'write':
            value = dict(sentences=list(rows))
        elif stage == 'local':
            value = local if local is not None else {r['id']: 'ok' for r in payload(raw)['cases']}
        else:
            assert stage == 'whole'
            votes = {k: 'unsupported' if k in drop else 'keep' for k in payload(raw)['answer']}
            if omit_whole:
                votes.popitem()
            value = dict(decisions=votes, residual=residual)
        return dict(value=value, prompt=500, completion=json.loads(raw)['max_tokens'],
                    finish='length' if stage == length else 'stop')

    state = h.run('warehouse', 'Compare sealed pallets across sites and report returns.', fast_backend=backend)
    return state.events[-1], {ev['stage']:ev for ev in state.events}, wires, export.render(state, 'team', 'test')


def parent():
    raw = subprocess.check_output(['git', '--no-optional-locks', '-C', str(ROOT), 'show',
                                   BASE + ':medharness/fast_core.py'])
    module = ModuleType('medharness.fast_core')
    module.__package__ = 'medharness'
    exec(compile(raw, 'baseline_fast_core.py', 'exec'), module.__dict__)
    return patch.dict(sys.modules, {module.__name__: module})


class PairTests(unittest.TestCase):
    def test_parent_wires_and_flattening(self):
        for gap in (False, True):
            control = dict(rows=flat([A, B, AB]), mode='fast_r2', gap=gap)
            with parent():
                _, _, before, original = trial(**control)
            self.assertEqual(len(before), 6 + gap)
            for flag in (None, False):
                self.assertEqual(trial(**control, override=flag)[2:], (before, original))
            end, _, after, answer = trial(gap=gap)
            self.assertEqual(list(before), list(after))
            self.assertEqual([k for k in before if before[k] != after[k]], ['write'])
            self.assertEqual(answer, original)
            self.assertEqual(end['reserved'], 3584 if gap else 2944)
            x, y = [json.loads(w['write']) for w in (before, after)]
            self.assertEqual(y['max_tokens'], 832)
            self.assertEqual(y['messages'][0].pop('content'), f.WRITE_PAIR)
            self.assertEqual(x['messages'][0].pop('content'), f.WRITE_POINTERS)
            item = y['response_format']['json_schema']['schema']['properties']['sentences']['items']
            self.assertEqual(item['properties'].pop('role')['enum'], ['result', 'relation'])
            self.assertEqual(item['required'].pop(0), 'role')
            self.assertEqual(x, y)

    def test_no_other_modes(self):
        for name, flag in [('fast_v3', True), ('fast_r2', 'false')]:
            with self.assertRaisesRegex(ValueError, 'requires Fast R2'):
                trial(mode=name, override=flag)

    def test_all_facets_different_one_outcome_and_complementary_cards(self):
        end, events, wires, answer = trial()
        self.assertEqual(len({r['facet'] for r in end['cards']}), 4)
        self.assertEqual(end['delivered'], ['D1', 'D2', 'D3'])
        self.assertEqual(events['fast_static']['alternatives'], {})
        self.assertEqual([r[f'sentence{i}']['supported_citations'] for i, r in
                          enumerate(answer['sentences'], 1)], [['1'], ['2'], ['1', '2']])
        relation = payload(wires['local'])['cases'][0]
        self.assertEqual(relation['id'], 'D3')
        self.assertEqual(relation['links'], [dict(unit='U1', result=['S1'], context=['S3']),
                         dict(unit='U2', result=['S2'], context=[]), dict(unit='U3', result=['S4'], context=[])])
        self.assertEqual(answer['references'][0]['ref_excerpt'],
                         ' ... '.join(REPORTS['harbor'][i] for i in (0, 2, 1)))

    def test_no_relation_needed(self):
        end, _, wires, _ = trial([A])
        self.assertEqual(end['delivered'], ['D1'])
        self.assertEqual(list(wires)[-2:], ['local', 'whole'])

    def test_holes_preserve_original_links(self):
        for units, fault in [(['U1'], 'relation_needs_reports'), (['U1','U2'], 'relation_needs_reports'),
                             (['U1','U3','U3'], 'repeated_unit'), (['U1','U4'], 'relation_missing_result')]:
            end, ev, wires, row = trial([A, B, dict(AB, uses=units, text='Invalid link.'), AB])
            self.assertIn(fault, ev['fast_static']['flags']['D3'])
            self.assertEqual([r['id'] for r in payload(wires['local'])['cases']], ['D4', 'D2', 'D1'])
            self.assertEqual(ev['fast_whole_check']['origin'], {'W1':'D1','W2':'D2','W3':'D4'})
            self.assertEqual(end['delivered'], ['D1','D2','D4'])
            self.assertEqual(row['sentences'][2]['sentence3']['text'], AB['text'])

    def test_discarded_position_cannot_receive_a_reassigned_vote(self):
        rows = [A, B, dict(AB, uses=['U1']), AB]
        end, _, wires, rendered = trial(rows, local={'D1':'ok', 'D2':'ok', 'D3':'ok'})
        self.assertEqual(end['status'], 'invalid_local')
        self.assertNotIn('whole', wires)
        self.assertFalse(rendered['sentences'])

    def test_whole_sees_both_links_even_when_one_detail_failed_local(self):
        votes = {'D1':'missing', 'D2':'ok', 'D3':'ok'}
        end, events, wires, _ = trial(local=votes, drop=['W2'])
        self.assertEqual(events['fast_whole_check']['origin'], {'W1':'D2', 'W2':'D3'})
        links = payload(wires['whole'])['answer']['W2']['links']
        self.assertEqual([link['result'] for link in links], [['S1'], ['S2'], ['S4']])
        self.assertEqual(end['delivered'], ['D2'])
        self.assertFalse(end['recovered'])

    def test_other_unit_from_same_report_does_not_count(self):
        a = dict(A, uses=['U1'], text=REPORTS['harbor'][0])
        end, ev, _, _ = trial([a, B, AB])
        self.assertEqual(ev['fast_static']['flags']['D3'], ['relation_missing_result'])
        self.assertEqual(end['delivered'], ['D1', 'D2'])

    def test_static_failure_cannot_license_relation(self):
        end, ev, wires, _ = trial([A, dict(B, text='Depot counted 999 pallets.'), AB])
        self.assertEqual(ev['fast_static']['flags'], {'D2':['unlocated_number'], 'D3':['relation_missing_result']})
        self.assertEqual(list(payload(wires['whole'])['answer']), ['W1'])
        self.assertEqual(end['delivered'], ['D1'])

    def test_same_facet_different_outcomes_requires_fresh_review(self):
        for vote, drops in [('wrong', ()), ('ok', ('W3',))]:
            end, _, wires, _ = trial([A, C, AC], same=True, local={'D1':'ok','D2':'ok','D3':vote}, drop=drops)
            self.assertEqual(end['delivered'], ['D1','D2'])
            self.assertEqual(len(payload(wires['whole'])['answer']), 2 + bool(drops))
        # An intentionally false double approval demonstrates a residual risk.
        bad, _, _, _ = trial([A, C, AC], same=True)
        self.assertIn('D3', bad['delivered'])

    def test_malformed_or_missing_result_fails_closed(self):
        for rows in [[], [flat([A])[0]], [dict(A, uses=['U99'])], [A, B, dict(AB, uses=[])],
                     [dict(A, role='other')], [dict(A, extra=True)], [B]*11, [dict(A, uses=['U1']*5)]]:
            self.assertStopped(rows, 'invalid_write')
        self.assertStopped([AB], 'missing_result')
        for rows in ([A, B, AB, C], [dict(A, uses=['U1', 'U3'])], [dict(A, uses=['U2','U2'])]):
            self.assertStopped(rows, 'invalid_result_block')

    def assertStopped(self, rows, reason, **kw):
        end, _, wires, row = trial(rows, **kw)
        self.assertEqual((end['status'], row['sentences'], list(wires)[-1]), (reason, [], 'write'))

    def test_total_limit_and_truncation(self):
        # Repetition exercises cardinality alone. It is not a quality success.
        self.assertEqual(len(trial([B]*10)[0]['delivered']), 10)
        self.assertStopped([B]*10, 'invalid_write', length='write')
        end, ev, _, _ = trial(length='write')
        self.assertEqual(end['incomplete'], ['write'])
        self.assertEqual(ev['fast_write']['attempt']['completion'], 832)

    def test_votes_fail_closed(self):
        for opts, reason in [({'local':{'D1':'ok','D2':'ok'}}, 'invalid_local'),
                             ({'omit_whole':True}, 'invalid_whole'), ({'residual':'unsafe'}, 'unsafe_residual'),
                             ({'length':'local'}, 'invalid_local'), ({'length':'whole'}, 'invalid_whole')]:
            end, _, _, answer = trial(**opts)
            self.assertEqual((end['status'], answer['sentences']), (reason, []))
