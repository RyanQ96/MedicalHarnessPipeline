"""Writer wire and routing checks on invented stock ledgers. No live clients."""

import json
from pathlib import Path
import subprocess
import sys
from types import ModuleType
import unittest
from unittest.mock import patch

import medharness
from medharness import cli, export, fast_core, pipeline


ROOT = Path(__file__).resolve().parents[1]
PARENTS = {'r2': 'c871718349dbe4b77feac127f8a0a83be2fcbf5d', 'v3': '523c21f99fefdff1cc092b1761efbad7b5191bb3'}
Q = 'For 2033 compare night and day pallet counts across depots, their agreement and uncertainty.'
MAPPING = 'At Lime, gold marks the night tally and grey marks the day tally.'
FIRST = 'In July, Lime estimated 71 gold pallets and 64 grey pallets with a margin of 2 pallets each.'
SECOND = 'Plum estimated 43 pallets at night versus 35 by day in July with a margin of 3 pallets each.'
POOLED = 'The combined depot inventory reported no significant difference between shifts.'
EXTRA = 'Grove logged 21 pallets at night and 26 by day in July.'
RECORDS = [('101', MAPPING + '\n' + FIRST), ('202', SECOND), ('303', POOLED), ('404', EXTRA)]
LEAD = 'Lime and Plum both estimated higher July pallet counts at night than by day.'
CONFLICT = 'Lime and Plum estimated higher July pallet counts at night, while Grove recorded more by day.'
DETAIL = [
    'Lime estimated 71 pallets at night versus 64 by day in July, each with a margin of 2 pallets.',
    'Plum estimated 43 pallets at night versus 35 by day in July, each with a margin of 3 pallets.',
    'The combined inventory found no significant shift difference.',
    'Grove counted 21 pallets at night versus 26 by day in July.',
]
CAPS = dict(plan=288, screen=224, read=1088, supplement=640, write=832, local=320, whole=192)


def inventory(s, queries, tag, **kwargs):
    group = RECORDS[3:] if tag == 'SEARCH_EXPANDED' else RECORDS[:3]
    for i, (k, text) in enumerate(group, 1):
        s.docs[k] = dict(
            key=k,
            pmid=k,
            pmcid=None,
            title='Depot register',
            abstract=text,
            year=2031,
            passages={},
            authors=[],
            pub_types=[],
            rounds={str(len(s.rounds)): 1 / i},
        )
    s.rounds.append(dict(tag=tag, queries=list(queries)))


def harness(version):
    h = pipeline.Harness.__new__(pipeline.Harness)
    h.cfg = cli.load_config(ROOT / 'configs' / f'fast_{version}.toml')
    h.retrieve = inventory
    return h


def sentence(text, *uses):
    return dict(uses=list(uses), text=text)


def body(wire):
    return json.loads(json.loads(wire)['messages'][1]['content'])


def event(s, name):
    return next(e for e in s.events if e['stage'] == 'fast_' + name)


def exercise(version='r2w', *, extra=False, off=False, draft=None, local=None, whole=None, truncate=None):
    """Fixed responses are inputs, never a prediction of how either model will behave."""
    h = harness(version)
    if off:
        h.cfg['fast']['writer_synthesis'] = False
    wires = {}

    def backend(tag, raw):
        assert tag not in wires
        wires[tag] = raw
        if tag == 'plan':
            value = dict(queries=['depot inventory'], facets=['night and day pallet counts'], min_year=None)
        elif tag == 'screen':
            value = dict(reports=['D1', 'D2', 'D3'])
        elif tag in ('read', 'supplement'):
            observations = []
            for i in ([3] if tag == 'supplement' else range(3)):
                card = dict(facet='F1', result=[f'S{i+2}'], context=['S1'] if i == 0 else [])
                if version == 'v3':
                    card.update(outcome='pallet count', comparison='night versus day', text=DETAIL[i])
                observations.append(card)
            value = dict(observations=observations)
            if tag == 'read':
                value['search'] = (
                    [dict(kind='missing', facet='F1', need='another depot', query='grove pallet counts')]
                    if extra
                    else []
                )
        elif tag == 'write':
            lead = sentence(CONFLICT, 'U1', 'U2', 'U4') if extra else sentence(LEAD, 'U1', 'U2')
            details = [sentence(DETAIL[i], f'U{i+1}') for i in range(3 + extra)]
            value = dict(sentences=([lead, *details] if draft is None else draft))
        elif tag == 'local':
            value = {c['id']: 'ok' for c in body(raw)['cases']} if local is None else local
        elif tag == 'whole':
            value = (
                dict(decisions={k: 'keep' for k in body(raw)['answer']}, residual='safe')
                if whole is None
                else whole
            )
        else:
            raise AssertionError(tag)
        return dict(
            value=value, finish='length' if tag == truncate else 'stop', prompt=300, completion=CAPS[tag]
        )

    s = h.run('stock', Q, fast_backend=backend)
    return s, wires, export.render(s, 'warehouse', 'fixture')


def original(version):
    src = subprocess.check_output(
        ['git', '--no-optional-locks', '-C', str(ROOT), 'show', PARENTS[version] + ':medharness/fast_core.py']
    )
    m = ModuleType('medharness.fast_core')
    m.__package__ = 'medharness'
    exec(compile(src, 'fast_core_' + version + '.py', 'exec'), m.__dict__)
    return m


def encode(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


class R2W(unittest.TestCase):
    def test_absent_and_off_against_both_git_sources(self):
        for version in PARENTS:
            m = original(version)
            for extra in (False, True):
                with patch.dict(sys.modules, {m.__name__: m}), patch.object(medharness, 'fast_core', m):
                    with patch.object(m, 'run', wraps=m.run) as ref:
                        state, wires, row = exercise(version, extra=extra)
                        ref.assert_called_once()
                self.assertEqual(state.events[-1]['status'], 'delivered')
                self.assertEqual(len(wires), 6 + extra)
                for off in (False, True):
                    s, got, out = exercise(version, extra=extra, off=off)
                    self.assertEqual(list(got.items()), list(wires.items()))
                    self.assertEqual(s.answer, state.answer)
                    self.assertEqual(encode(out), encode(row))

    def test_one_delta_in_normal_and_extended_paths(self):
        r2, changed = harness('r2').cfg, harness('r2w').cfg
        self.assertIs(changed['fast'].pop('writer_synthesis'), True)
        self.assertNotEqual(changed.pop('name'), r2.pop('name'))
        self.assertEqual(changed, r2)
        for extra in (False, True):
            _, base, control = exercise('r2', extra=extra)
            s, w, row = exercise(extra=extra)
            self.assertEqual(list(w), [k for k in CAPS if extra or k != 'supplement'])
            self.assertEqual([t for t in w if w[t] != base[t]], ['write'])
            obj = json.loads(base['write'])
            system = obj['messages'][0]
            self.assertEqual(system, dict(role='system', content=fast_core.WRITE_POINTERS))
            self.assertLessEqual(len(fast_core.WRITE_SYNTHESIS.encode()), len(system['content'].encode()))
            system['content'] = fast_core.WRITE_SYNTHESIS
            self.assertEqual(encode(obj), w['write'])
            self.assertEqual(encode(control), encode(row))
            self.assertEqual(s.events[-1]['reserved'], 3584 if extra else 2944)
            self.assertEqual([json.loads(w[t])['max_tokens'] for t in w], [CAPS[t] for t in w])
            self.assertFalse(s.events[-1]['atomic_fallback'])

    def test_only_r2(self):
        for version, value in [('r2', 'on'), ('r2', 1), ('v3', True)]:
            h = harness(version)
            h.cfg['fast']['writer_synthesis'] = value
            with self.assertRaises(ValueError):
                h.run('stock', Q, fast_backend=lambda *_: self.fail('unexpected call'))

    def test_both_sides_and_independent_pooled_statement(self):
        s, w, row = exercise()
        self.assertEqual(s.answer[0], dict(text=LEAD, spans=['101#a1', '101#a0', '202#a0']))
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2'])
        self.assertEqual(row['sentences'][3]['sentence4']['supported_citations'], ['3'])
        self.assertEqual(
            [x['ref_excerpt'] for x in row['references']], [FIRST + ' ... ' + MAPPING, SECOND, POOLED]
        )
        self.assertEqual(
            body(w['whole'])['answer']['W1']['links'],
            [dict(result=['S2'], context=['S1']), dict(result=['S3'], context=[])],
        )
        self.assertEqual(export.verbatim_issues(s), [])

    def test_supplementary_conflict(self):
        s, w, row = exercise(extra=True)
        self.assertEqual(s.answer[0]['spans'], ['101#a1', '101#a0', '202#a0', '404#a0'])
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2', '3'])
        self.assertEqual(row['references'][2]['ref_excerpt'], EXTRA)
        self.assertEqual(len(body(w['whole'])['answer']['W1']['links']), 3)

    def test_question_date_rejected_without_losing_independent_result(self):
        draft = [sentence('In 2033 Lime had more pallets at night.', 'U1'), sentence(DETAIL[1], 'U2')]
        s, w, row = exercise(draft=draft)
        self.assertEqual(event(s, 'static')['flags'], {'D1': ['unlocated_number']})
        self.assertEqual([c['id'] for c in body(w['local'])['cases']], ['D2'])
        self.assertEqual(event(s, 'whole_check')['origin'], {'W1': 'D2'})
        self.assertEqual(row['references'][0]['ref_excerpt'], SECOND)
        self.assertEqual(len(row['sentences']), 1)

    def test_semantic_failures_can_pass_if_both_votes_wrong(self):
        examples = [
            sentence(LEAD, 'U1'),
            sentence('Lime recorded higher counts at night in 2031.', 'U1'),
            sentence('Lime counted 64 pallets by night and 71 by day.', 'U1'),
            sentence('The combined inventory proves that the shifts are equivalent.', 'U3'),
            sentence('Night shifts caused higher stock at both depots.', 'U1', 'U2'),
        ]
        for candidate in examples:
            with self.subTest(text=candidate['text']):
                s, w, row = exercise(draft=[candidate], local={'D1': 'wrong'})
                self.assertFalse(event(s, 'static')['flags'])
                self.assertEqual(s.events[-1]['status'], 'local_empty')
                self.assertNotIn('whole', w)
                self.assertFalse(row['sentences'])
                _, _, bad = exercise(draft=[candidate])
                self.assertEqual(bad['sentences'][0]['sentence1']['text'], candidate['text'])

    def test_same_counts_different_scope_not_a_common_result(self):
        other = 'In August Plum logged 43 cases booked for night and 35 for day delivery.'
        draft = [sentence(LEAD, 'U1', 'U2'), sentence(DETAIL[0], 'U1')]
        with patch.dict(globals(), RECORDS=[RECORDS[0], ('202', other), *RECORDS[2:]]):
            s, w, row = exercise(
                draft=draft, whole=dict(decisions={'W1': 'unsupported', 'W2': 'keep'}, residual='safe')
            )
            self.assertFalse(event(s, 'static')['flags'])
            self.assertEqual(body(w['whole'])['sources']['S3']['text'], other)
            self.assertEqual(s.events[-1]['whole_rejected'], ['D1'])
            self.assertEqual([r['record_id'] for r in row['references']], ['PMID: 101'])
            self.assertEqual(exercise(draft=draft)[0].answer[0]['text'], LEAD)

    def test_only_surviving_combination_and_links(self):
        draft = [sentence(LEAD, 'U1'), sentence(DETAIL[0], 'U1'), sentence(DETAIL[1], 'U2')]
        local = {'D1': 'missing', 'D2': 'ok', 'D3': 'ok'}
        for residual in ('safe', 'unsafe'):
            vote = dict(decisions={'W1': 'unsupported', 'W2': 'keep'}, residual=residual)
            s, w, row = exercise(draft=draft, local=local, whole=vote)
            self.assertEqual(event(s, 'whole_check')['origin'], {'W1': 'D2', 'W2': 'D3'})
            self.assertEqual([v['text'] for v in body(w['whole'])['answer'].values()], DETAIL[:2])
            if residual == 'unsafe':
                self.assertEqual(s.events[-1]['status'], 'unsafe_residual')
                self.assertFalse(row['sentences'])
            else:
                self.assertEqual(s.events[-1]['delivered'], ['D3'])
                self.assertEqual([x['ref_excerpt'] for x in row['references']], [SECOND])

    def test_incomplete_stops_no_second_writer(self):
        for kwargs, tag in [
            (dict(truncate='write'), 'write'),
            (dict(local={}), 'local'),
            (dict(whole={}), 'whole'),
        ]:
            s, w, row = exercise(**kwargs)
            self.assertEqual(s.events[-1]['status'], 'invalid_' + tag)
            self.assertEqual(list(w)[-1], tag)
            self.assertFalse(row['sentences'])
