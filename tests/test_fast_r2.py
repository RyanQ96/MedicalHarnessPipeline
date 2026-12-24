"""Only invented inventory records and a deterministic in-memory backend."""

import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

import medharness
from medharness import cli, export, fast_core as core
from medharness.pipeline import Harness

BASE = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
ROOT = Path(__file__).resolve().parents[1]
Q = 'Compare crate counts at the east and west stores in May. Include conflicting counts.'
FACET = 'May crate counts at both stores'
MAP = 'Blue stands for east and red stands for west.'
A = 'May receipts show 13 blue crates and 19 red crates, with an uncertainty of 2 crates each.'
B = 'May audit totals were 25 crates at the east store versus 18 at the west store.'
C = 'A separate May log shows 15 crates in the east store and 21 in the west store.'
PROSE = [
    'In May east had 13 crates versus 19 in west, each uncertain by 2 crates.',
    'The May audit reported 25 crates in east versus 18 in west.',
    'The separate May log listed 15 crates in east versus 21 in west.',
]
BAD = 'May totals were 19 crates in east and 13 in west.'
FIELDS = ['facet', 'result', 'context']
CAP = dict(plan=288, screen=224, read=1088, supplement=640, write=832, local=320, whole=192)


def inventory(s, queries, tag, **kwargs):
    extra = tag == 'SEARCH_EXPANDED'
    records = [('33', C)] if extra else [('11', MAP + '\n' + A), ('22', B)]
    for pos, (k, body) in enumerate(records, 1):
        s.docs[k] = dict(
            key=k,
            pmid=k,
            pmcid=None,
            title='Store inventory',
            abstract=body,
            year=None,
            passages={},
            authors=[],
            pub_types=[],
            rounds={str(len(s.rounds)): 1 / pos},
        )
    s.rounds.append(dict(tag=tag, queries=list(queries)))


def ptr(*ids, facet='F1', context=()):
    return dict(facet=facet, result=list(ids), context=list(context))


def sentence(i, text=None):
    return dict(uses=[f'U{i}'], text=text or PROSE[i - 1])


def event(s, tag):
    return next(e for e in s.events if e['stage'] == 'fast_' + tag)


def payload(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


def run(mode='r2', extra=False, fail='', **overrides):
    h = Harness.__new__(Harness)
    h.cfg = cli.load_config(ROOT / 'configs' / ('fast_r2.toml' if mode == 'r2' else 'fast_v3.toml'))
    if mode == 'off':
        h.cfg['fast']['reader_pointers'] = False
    h.retrieve = inventory
    wires, replies = {}, {}

    def backend(tag, raw):
        assert tag not in wires
        wires[tag] = raw
        if tag == 'plan':
            obj = dict(queries=['store counts'], facets=[FACET, 'Returns'], min_year=None)
        elif tag == 'screen':
            obj = dict(reports=['D1', 'D2'])
        elif tag in ('read', 'supplement'):
            cards = [ptr('S2', context=['S1']), ptr('S3')] if tag == 'read' else [ptr('S4')]
            if mode != 'r2':
                for i, c in enumerate(cards):
                    c.update(outcome='crates', comparison='east vs west', text=PROSE[i if tag == 'read' else 2])
            obj = dict(observations=cards)
            if tag == 'read':
                obj['search'] = (
                    [
                        dict(
                            kind='conflict',
                            facet='F1',
                            need='Resolve differences',
                            query='independent crate inventory',
                        )
                    ]
                    if extra
                    else []
                )
        elif tag == 'write':
            obj = dict(sentences=[sentence(i + 1) for i, _ in enumerate(payload(raw)['observations'])])
        elif tag == 'local':
            obj = {c['id']: 'ok' for c in payload(raw)['cases']}
        elif tag == 'whole':
            obj = dict(decisions={k: 'keep' for k in payload(raw)['answer']}, residual='safe')
        else:
            raise AssertionError(tag)
        if tag in overrides:
            obj = overrides[tag](obj)
        replies[tag] = obj
        return dict(value=obj, prompt=300, completion=CAP[tag], finish='length' if tag == fail else 'stop')

    s = h.run('inventory', Q, fast_backend=backend)
    return s, wires, export.render(s, 'bins', 'dry'), replies


def parent():
    raw = subprocess.check_output(
        ['git', '--no-optional-locks', '-C', str(ROOT), 'show', BASE + ':medharness/fast_core.py']
    )
    old = ModuleType('medharness.fast_core')
    old.__package__ = 'medharness'
    exec(compile(raw, 'fast_core_at_523c21f.py', 'exec'), old.__dict__)
    return old


class R2(unittest.TestCase):
    def test_actual_parent_default_and_off(self):
        old = parent()
        self.assertEqual(old.CAP, core.CAP)
        self.assertEqual(old.CONTEXT, core.CONTEXT)
        for extra in (False, True):
            with patch.dict(sys.modules, {'medharness.fast_core': old}), patch.object(
                medharness, 'fast_core', old
            ):
                with patch.object(old, 'run', wraps=old.run) as ref:
                    original = run('v3', extra)
                    ref.assert_called_once()
            for mode in ('v3', 'off'):
                s, w, r, v = run(mode, extra)
                self.assertEqual((w, r, v), original[1:])
                self.assertEqual(json.dumps(r).encode(), json.dumps(original[2]).encode())
                self.assertEqual(s.events[-1]['status'], 'delivered')
                self.assertNotIn('atomic_fallback', s.events[-1])

    def test_conflict_and_normal_contract(self):
        for extra in (False, True):
            s, w, r, _ = run(extra=extra)
            control, base, rendered, _ = run('v3', extra)
            self.assertEqual(list(w), [k for k in CAP if extra or k != 'supplement'])
            self.assertEqual(s.events[-1]['reserved'], 3584 if extra else 2944)
            self.assertEqual({k: json.loads(raw)['max_tokens'] for k, raw in w.items()}, {k: CAP[k] for k in w})
            self.assertTrue(s.events[-1]['reader_pointers'])
            self.assertFalse(s.events[-1]['atomic_fallback'])
            self.assertEqual(s.evidence, control.evidence)
            for k in ('plan', 'screen', 'local', 'whole'):
                self.assertEqual(w[k], base[k])
            for k in (['read', 'supplement'] if extra else ['read']):
                self.assertEqual(json.loads(w[k])['messages'][1], json.loads(base[k])['messages'][1])

                def props(z):
                    return json.loads(z[k])['response_format']['json_schema']['schema']['properties']

                expected = props(base)
                obs = expected['observations']['items']
                for field in ('outcome', 'comparison', 'text'):
                    obs['required'].remove(field)
                    del obs['properties'][field]
                self.assertEqual(props(w), expected)
                self.assertEqual(list(props(w)['observations']['items']['properties']), FIELDS)
            data = payload(w['write'])
            self.assertEqual(data['facets'], {'F1': FACET})
            self.assertEqual(data['sources'], payload(base['write'])['sources'])
            self.assertTrue(all(list(c) == ['id', *FIELDS] for c in data['observations']))
            self.assertEqual(data['observations'][0], dict(id='U1', **ptr('S2', context=['S1'])))
            self.assertEqual(r, rendered)
            self.assertEqual(json.dumps(r).encode(), json.dumps(rendered).encode())
            self.assertEqual(r['references'][0]['ref_excerpt'], A + ' ... ' + MAP)
            self.assertEqual(len(r['sentences']), 2 + extra)
            self.assertEqual(export.verbatim_issues(s), [])

    def test_bad_contract(self):
        for x in (
            ptr(),
            ptr('S9'),
            ptr('S1', facet='F3'),
            dict(ptr('S1'), text=A),
            dict(ptr('S2'), outcome='crates'),
            dict(result=['S1'], facet='F1'),
            ['F1', ['S1'], []],
        ):
            s, w, r, _ = run(read=lambda p: dict(p, observations=[x]))
            self.assertEqual(event(s, 'read')['attempt']['outcome'], 'invalid')
            self.assertNotIn('write', w)
            self.assertFalse(r['sentences'])

    def test_mixed_duplicate_and_overlap(self):
        cards = [
            ptr('S2', 'S3'),
            ptr('S2', context=['S3']),
            ptr('S2', 'S2'),
            ptr('S2', context=['S1', 'S1']),
            ptr('S2', context=['S2', 'S1']),
            ptr('S2', context=['S1']),
            ptr('S2', facet='F2', context=['S1']),
        ]
        s, w, _, _ = run(extra=True, read=lambda p: dict(p, observations=cards))
        self.assertEqual(event(s, 'bind')['normalized'], [5])
        self.assertEqual(
            event(s, 'bind')['dropped'], [[i, 'mixed_or_repeated'] for i in range(1, 5)] + [[6, 'duplicate']]
        )
        self.assertEqual(event(s, 'read')['result']['observations'], cards)
        self.assertEqual(s.events[-1]['challenge'], 'missing_conflict_sides')
        self.assertEqual(
            payload(w['write'])['observations'], [dict(id='U1', **cards[5]), dict(id='U2', **cards[6])]
        )

    def test_overlap_rescue_cannot_create_conflict(self):
        rows = [ptr('S2', context=['S2', 'S1']), ptr('S3')]
        s, w, _, _ = run(extra=True, read=lambda p: dict(p, observations=rows))
        self.assertEqual(len(s.events[-1]['cards']), 2)
        self.assertNotIn('supplement', w)

    def test_hidden_first_read_ids_invalid_in_supplement(self):
        s, w, _, _ = run(extra=True, supplement=lambda _: dict(observations=[ptr('S2')]))
        self.assertEqual(s.events[-1]['incomplete'], ['supplement'])
        self.assertNotIn('S4', payload(w['write'])['sources'])

    def test_invalid_writer_no_extractive_default(self):
        for opts in (dict(fail='write'), dict(write=lambda _: dict(sentences=[]))):
            s, w, r, _ = run(**opts)
            self.assertEqual(s.events[-1]['status'], 'invalid_write')
            self.assertEqual(list(w)[-1], 'write')
            self.assertFalse(r['sentences'])
            self.assertTrue(run('v3', **opts)[2]['sentences'])

    def test_one_rejected_position_loses_v3_recourse(self):
        opts = dict(
            write=lambda _: dict(sentences=[sentence(1, BAD), sentence(2)]), local=lambda v: dict(v, D1='wrong')
        )
        prior = run('v3', **opts)
        self.assertEqual(event(prior[0], 'route')['recovered'], {'D1': ['U1']})
        self.assertEqual(len(prior[2]['sentences']), 2)
        s, w, r, _ = run(**opts)
        self.assertEqual(event(s, 'static')['alternatives'], {})
        self.assertEqual(event(s, 'static')['omitted'], [])
        self.assertEqual(event(s, 'route')['without_alternative'], {'D1': ['U1']})
        self.assertEqual(set(payload(w['whole'])['answer']), {'W1'})
        self.assertEqual(event(s, 'whole_check')['origin'], {'W1': 'D2'})
        self.assertEqual([c['id'] for c in payload(w['local'])['cases']], ['D2', 'D1'])
        self.assertEqual(len(r['sentences']), 1)
        self.assertEqual(r['references'][0]['ref_excerpt'], B)

    def test_unsupported_number_blocks_before_local(self):
        s, w, r, _ = run(write=lambda _: dict(sentences=[sentence(1, 'East received 99 crates.')]))
        self.assertEqual(event(s, 'static')['flags'], {'D1': ['unlocated_number']})
        self.assertEqual(event(s, 'static')['omitted'], ['U2'])
        self.assertEqual(s.events[-1]['status'], 'static_empty')
        self.assertNotIn('local', w)
        self.assertFalse(r['references'])

    def test_invalid_votes_or_unsafe_residual(self):
        for status, opts in [
            ('invalid_local', dict(local=lambda _: {})),
            ('invalid_whole', dict(whole=lambda _: {})),
            ('unsafe_residual', dict(whole=lambda v: dict(v, residual='unsafe'))),
            ('local_empty', dict(local=lambda v: {k: 'missing' for k in v})),
        ]:
            s, w, r, _ = run(**opts)
            self.assertEqual(s.events[-1]['status'], status)
            self.assertFalse(r['sentences'])
            if 'local' in status:
                self.assertNotIn('whole', w)

    def test_whole_reject_does_not_resurrect_a_case(self):
        s, _, r, _ = run(whole=lambda _: dict(decisions={'W1': 'keep', 'W2': 'unsupported'}, residual='safe'))
        self.assertEqual(s.events[-1]['delivered'], ['D1'])
        self.assertEqual(len(r['references']), 1)
        self.assertEqual(r['sentences'][0]['sentence1']['text'], PROSE[0])

    def test_semantic_counterexample_two_erroneous_approvals(self):
        s, _, r, _ = run(write=lambda _: dict(sentences=[sentence(1, BAD)]))
        self.assertEqual(event(s, 'static')['flags'], {})
        self.assertEqual(r['sentences'][0]['sentence1']['text'], BAD)

    def test_same_path_collapse_keeps_all_source_bytes(self):
        def sides(packet):
            one = packet['observations'][0]
            other = dict(one)
            if 'text' in one:
                one['text'] = 'East had 13 crates in May.'
                other['text'] = 'West had 19 crates in May.'
            return dict(packet, observations=[one, other])

        # One line contains both observations. A single pointer can still expose the full pair.
        opts = dict(read=sides, write=lambda _: dict(sentences=[sentence(1)]))
        _, old, _, _ = run('v3', **opts)
        s, new, _, _ = run(**opts)
        self.assertEqual(event(s, 'bind')['dropped'], [[2, 'duplicate']])
        self.assertEqual(len(payload(old['write'])['observations']), 2)
        self.assertEqual(len(payload(new['write'])['observations']), 1)
        self.assertEqual(payload(old['write'])['sources'], payload(new['write'])['sources'])

    def test_reject_incompatible_switch_before_planning(self):
        for k, v in [('reader_pointers', 'on'), ('reader_overlap', 'reject'), ('whole', 'legacy')]:
            h = Harness.__new__(Harness)
            h.cfg = cli.load_config(ROOT / 'configs/fast_r2.toml')
            h.cfg['fast'][k] = v
            with self.assertRaises(ValueError):
                h.run('stock', Q, fast_backend=lambda *_: self.fail('unexpected call'))

    def test_unknown_call_is_charged_and_terminal(self):
        def lost(_):
            raise TimeoutError('synthetic')

        for tag in ('read', 'supplement', 'write', 'local', 'whole'):
            s, w, r, _ = run(extra=True, **{tag: lost})
            summary = s.events[-1]
            self.assertEqual(summary['status'], tag + '_transport_or_usage')
            self.assertEqual(summary['reserved'], sum(CAP[t] for t in w))
            self.assertEqual(summary['usage_unknown'], 1)
            self.assertEqual(list(w)[-1], tag)
            self.assertFalse(r['sentences'])
