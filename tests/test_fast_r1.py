"""Fictional stock counts only. Never initialize retrieval or a model client."""

from copy import deepcopy
from hashlib import sha256
import json
import sys
from pathlib import Path
import unittest

from medharness import cli, export, fast_core as fast
from medharness.pipeline import Harness


ROOT = Path(__file__).resolve().parents[1]
Q = 'Compare carton counts and returns at the two docks in April, including conflicting inventories.'
MAPPING = 'The blue scanner served the east dock and the red scanner served the west dock.'
TALLY = 'In April, blue counted 45 cartons and 7 returns, while red counted 30 cartons and 2 returns.'
TOLERANCE = 'Each April carton count had a possible error of 3 cartons.'
TALLY_B = 'The April recount recorded 24 cartons at the east dock and 33 at the west dock.'
TALLY_C = 'The independent April count recorded 40 cartons at the east dock and 29 at the west dock.'
COUNT = 'In April the east dock had 45 cartons and the west dock 30, each with a possible error of 3 cartons.'
RETURNS = 'In April the east dock had 7 returns and the west dock 2.'
SWAPPED = 'In April the east dock had 30 cartons and the west dock 45, each with a possible error of 3 cartons.'
GAP = dict(kind='conflict', facet='F1', need='Resolve opposing counts', query='carton counts independent audit')
STOCK = [
    ('11', 'Dock stock', '\n'.join([MAPPING, TALLY, TOLERANCE])),
    ('22', 'Second ledger', TALLY_B),
    ('33', 'Audit', TALLY_C),
]
FIELDS = ['facet', 'result', 'context', 'text']
CAPS = dict(plan=288, screen=224, read=1088, supplement=640, write=832, local=320, whole=192)


def encode(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode()


def digest(raw):
    return sha256(raw).hexdigest()


def inventory(s, queries, tag, **_):
    """Inject the records directly at the retrieval boundary. No index or search."""
    more = tag == 'SEARCH_EXPANDED'
    if tag not in ('initial', 'SEARCH_EXPANDED') or len(s.rounds) != int(more):
        raise AssertionError('unexpected retrieval')
    s.rounds.append(dict(tag=tag, queries=list(queries)))
    for i, (key, title, abstract) in enumerate(STOCK[2:] if more else STOCK[:2], 1):
        s.docs[key] = dict(
            key=key,
            pmid=key,
            pmcid=None,
            title=title,
            abstract=abstract,
            year=2020,
            authors=[],
            pub_types=[],
            passages={},
            rounds={str(int(more)): 1 / i},
        )


def make(version):
    h = Harness.__new__(Harness)
    h.cfg = cli.load_config(ROOT / 'configs' / ('fast_r1.toml' if version == 'r1' else 'fast_v3.toml'))
    if version == 'off':
        h.cfg['fast']['reader_compact'] = False
    h.retrieve = inventory
    return h


def atom(text, result='S2', context=('S1', 'S3'), facet='F1', outcome='cartons'):
    return dict(
        facet=facet,
        outcome=outcome,
        comparison='east and west docks in April',
        result=[result],
        context=list(context),
        text=text,
    )


def compact(obs):
    return {key: obs[key] for key in FIELDS}


def sent(text, *ids):
    return dict(uses=list(ids), text=text)


class Invented:
    """Deterministic inputs and public-shaped replies. Usage is synthetic at the caps."""

    def __init__(self, r1, extra=False, edits=None, truncate=None, lose=None):
        self.r1, self.extra, self.edits = r1, extra, edits or {}
        self.truncate, self.lose = truncate, lose
        self.wires = {}
        self.replies = {}

    def data(self, stage):
        return json.loads(json.loads(self.wires[stage])['messages'][1]['content'])

    def __call__(self, stage, wire):
        if stage in self.wires:
            raise AssertionError('repeated stage')
        self.wires[stage] = wire
        if self.lose == stage:
            raise TimeoutError('simulated')
        if stage == 'plan':
            reply = dict(facets=['carton counts and returns'], queries=['dock inventory'], min_year=None)
        elif stage == 'screen':
            reply = dict(reports=['D1', 'D2'])
        elif stage in ('read', 'supplement'):
            cards = (
                [atom(COUNT), atom(RETURNS, context=['S1'], outcome='returns'), atom(TALLY_B, 'S4', ())]
                if stage == 'read'
                else [atom(TALLY_C, 'S5', ())]
            )
            reply = dict(observations=[compact(c) for c in cards] if self.r1 else cards)
            if stage == 'read':
                reply['search'] = [deepcopy(GAP)] if self.extra else []
        elif stage == 'write':
            reply = dict(sentences=[sent(c['text'], c['id']) for c in self.data(stage)['observations']])
        elif stage == 'local':
            reply = {c['id']: 'ok' for c in self.data(stage)['cases']}
        elif stage == 'whole':
            reply = dict(decisions={k: 'keep' for k in self.data(stage)['answer']}, residual='safe')
        else:
            raise AssertionError('unexpected stage')
        if stage in self.edits:
            reply = self.edits[stage](reply)
        self.replies[stage] = deepcopy(reply)
        return dict(
            value=reply,
            finish='length' if stage == self.truncate else 'stop',
            prompt=300,
            completion=CAPS[stage],
        )


def exercise(version='r1', **kwargs):
    backend = Invented(version == 'r1', **kwargs)
    state = make(version).run('stock', Q, fast_backend=backend)
    return backend, state, export.render(state, 'warehouse', 'dry')


def signature(b, row):
    return dict(requests={t: digest(wire) for t, wire in b.wires.items()}, render=digest(encode(row)))


def event(s, name):
    return next(e for e in s.events if e['stage'] == 'fast_' + name)


def observations(*cards, challenge=False):
    return dict(observations=list(cards), search=[deepcopy(GAP)] if challenge else [])


def row(**overrides):
    return {**compact(atom(COUNT)), **overrides}


def frozen():
    raw = (ROOT / 'docs/fast_r1/v3_inventory.json').read_bytes()
    if digest(raw) != 'c1058f1700e67f39ecfbc97b03ad6ac536e39029bcd02abccc0123b764083e17':
        raise AssertionError('pre-edit fixture signature changed')
    return json.loads(raw)


class Packets(unittest.TestCase):
    def test_v3_baseline_before_edits(self):
        for extra, name in ((False, 'normal'), (True, 'conflict')):
            for mode in ('v3', 'off'):
                with self.subTest(mode=mode, extra=extra):
                    b, s, rendered = exercise(mode, extra=extra)
                    self.assertEqual(signature(b, rendered), frozen()[name])
                    self.assertTrue(s.answer)

    def test_schema_and_wire_delta(self):
        for extra in (False, True):
            control, old, base = exercise('v3', extra=extra)
            b, s, rendered = exercise(extra=extra)
            self.assertEqual(b.wires.keys(), control.wires.keys())
            for tag in b.wires:
                reference = json.loads(control.wires[tag])
                if tag in ('read', 'supplement'):
                    self.assertEqual(b.data(tag), control.data(tag))
                    fields = reference['response_format']['json_schema']['schema']['properties']['observations']
                    self.assertEqual(fields['maxItems'], 8 if tag == 'read' else 2)
                    item = fields['items']
                    self.assertFalse(item['additionalProperties'])
                    for key in ('outcome', 'comparison'):
                        del item['properties'][key]
                        item['required'].remove(key)
                    self.assertEqual(list(item['properties']), FIELDS)
                    self.assertEqual(item['required'], FIELDS)
                    system = reference['messages'][0]['content']
                    self.assertTrue(system.startswith(fast.READ))
                    reference['messages'][0]['content'] = fast.READ_COMPACT + system[len(fast.READ) :]
                if tag == 'write':
                    expected = control.data(tag)
                    for card in expected['observations']:
                        del card['outcome']
                        del card['comparison']
                        self.assertEqual(list(card), ['id', *FIELDS])
                    reference['messages'][1]['content'] = encode(expected).decode()
                    self.assertEqual(fast.WRITE, reference['messages'][0]['content'])
                self.assertEqual(encode(reference), b.wires[tag], tag)
            self.assertEqual(s.evidence, old.evidence)
            self.assertEqual(s.spans, old.spans)
            self.assertEqual(s.answer, old.answer)
            self.assertEqual(encode(rendered), encode(base))
            self.assertEqual(len(rendered['sentences']), 3 + extra)

    def test_limits_and_no_savings_by_early_return(self):
        self.assertEqual(fast.CONTEXT, 32768)
        self.assertEqual(fast.CAP, CAPS)
        for extra in (False, True):
            b, s, _ = exercise(extra=extra)
            self.assertEqual(list(b.wires), [k for k in CAPS if extra or k != 'supplement'])
            self.assertEqual(s.events[-1]['status'], 'delivered')
            self.assertEqual(s.events[-1]['attempts'], 6 + extra)
            self.assertEqual(s.events[-1]['reserved'], 3584 if extra else 2944)
            for tag, w in b.wires.items():
                self.assertEqual(json.loads(w)['max_tokens'], CAPS[tag])
                self.assertEqual(event(s, tag)['attempt']['request_sha256'], digest(w))

    def test_raw_property_order_and_canonical_forwarding(self):
        reverse = dict(reversed(list(row().items())))
        b, s, _ = exercise(edits={'read': lambda _: observations(reverse)})
        self.assertEqual(list(event(s, 'read')['result']['observations'][0]), FIELDS[::-1])
        self.assertEqual(list(b.data('write')['observations'][0]), ['id', *FIELDS])
        self.assertEqual(list(s.events[-1]['cards'][0]), ['id', *FIELDS])

    def test_config_and_reader_budget_parity(self):
        a, b = make('r1').cfg, make('v3').cfg
        self.assertIs(a['fast'].pop('reader_compact'), True)
        self.assertNotEqual(a.pop('name'), b.pop('name'))
        self.assertEqual(a, b)
        self.assertLessEqual(len(fast.READ_COMPACT.encode()), len(fast.READ.encode()))

    def test_strict_boolean_and_v3_only(self):
        for key, value in [
            ('reader_compact', 'on'),
            ('reader_compact', 1),
            ('reader_overlap', 'reject'),
            ('whole', 'legacy'),
        ]:
            h = make('r1')
            h.cfg['fast'][key] = value
            b = Invented(True)
            with self.assertRaises(ValueError):
                h.run('stock', Q, fast_backend=b)
            self.assertFalse(b.wires)

    def test_verifier_role_switch_preserved(self):
        for tag in ('local', 'whole'):
            wires = []
            for version in ('v3', 'r1'):
                h = make(version)
                h.cfg['fast']['admission'] = 'gpt'
                b = Invented(version == 'r1')
                s = h.run('stock', Q, fast_backend=b)
                self.assertTrue(s.answer)
                self.assertEqual(json.loads(b.wires[tag])['reasoning_effort'], 'low')
                wires.append(b.wires[tag])
            self.assertEqual(wires[0], wires[1])


class Binding(unittest.TestCase):
    def test_old_labels_unknown_and_missing_are_not_silently_projected(self):
        bad = [
            row(outcome='cartons'),
            row(comparison='west'),
            row(id='U0'),
            row(extra='bad'),
            row(result=[]),
            row(result=['S5']),
            row(context=['S0']),
            row(facet='F2'),
            row(text=None),
            row(context='S1'),
            ['F1', ['S2'], [], COUNT],
        ]
        bad.extend({k: v for k, v in row().items() if k != field} for field in FIELDS)
        for item in bad:
            with self.subTest(item=item):
                b, s, r = exercise(edits={'read': lambda _: observations(row(), item)})
                self.assertEqual(event(s, 'read')['attempt']['outcome'], 'invalid')
                self.assertEqual(s.events[-1]['status'], 'no_observations')
                self.assertNotIn('write', b.wires)
                self.assertFalse(r['sentences'])

    def test_v3_cannot_accept_r1_as_an_implicit_fallback(self):
        b, s, _ = exercise('v3', edits={'read': lambda _: observations(row())})
        self.assertEqual(event(s, 'read')['attempt']['outcome'], 'invalid')
        self.assertNotIn('write', b.wires)

    def test_blank_repeat_and_mixed_dropped_without_id_holes(self):
        bad = [
            row(text='  '),
            row(result=['S2', 'S2']),
            row(context=['S1', 'S1']),
            row(result=['S2', 'S4']),
            row(context=['S4']),
            row(result=['S4'], context=['S2', 'S4']),
        ]
        b, s, _ = exercise(edits={'read': lambda _: observations(*bad, row())})
        self.assertEqual(
            event(s, 'bind')['dropped'], [[1, 'blank']] + [[i, 'mixed_or_repeated'] for i in range(2, 7)]
        )
        self.assertEqual(b.data('write')['observations'], [dict(id='U1', **row())])
        self.assertEqual(s.answer, [dict(text=COUNT, spans=['11#a1', '11#a0', '11#a2'])])

    def test_redundant_context_only_normalizes_then_deduplicates(self):
        overlap = row(context=['S1', 'S2', 'S3'])
        b, s, _ = exercise(edits={'read': lambda _: observations(overlap, row(), row())})
        self.assertEqual(event(s, 'bind')['normalized'], [1])
        self.assertEqual(event(s, 'bind')['dropped'], [[2, 'duplicate'], [3, 'duplicate']])
        self.assertEqual(event(s, 'read')['result']['observations'][0], overlap)
        self.assertEqual(b.data('write')['observations'], [dict(id='U1', **row())])
        self.assertEqual(list(b.data('write')['sources']), ['S2', 'S1', 'S3'])

    def test_same_paths_different_facts_stay_distinct(self):
        b, s, r = exercise(edits={'read': lambda _: observations(row(), row(text=RETURNS))})
        self.assertEqual([c['text'] for c in b.data('write')['observations']], [COUNT, RETURNS])
        self.assertEqual([q['spans'] for q in s.answer], [['11#a1', '11#a0', '11#a2']] * 2)
        self.assertEqual(len(r['sentences']), 2)
        self.assertEqual(len(r['references']), 1)
        self.assertEqual(r['references'][0]['ref_excerpt'], ' ... '.join([TALLY, MAPPING, TOLERANCE]))
        self.assertEqual(export.verbatim_issues(s), [])

    def test_different_facets_survive(self):
        b, s, _ = exercise(
            edits={
                'plan': lambda p: dict(p, facets=['counts', 'comparisons']),
                'read': lambda _: observations(row(), row(facet='F2')),
            }
        )
        self.assertEqual([o['facet'] for o in b.data('write')['observations']], ['F1', 'F2'])
        self.assertEqual(event(s, 'bind')['dropped'], [])

    def test_removed_only_difference_collapses_and_shifts_later_id(self):
        # No synthetic placeholder can recover the missing distinction.
        for version in ('v3', 'r1'):

            def collide(r):
                first, _, other = r['observations']
                second = dict(first, outcome='returns') if version == 'v3' else dict(first)
                return observations(first, second, other)

            b, s, _ = exercise(version, edits={'read': collide})
            cards = b.data('write')['observations']
            self.assertEqual(len(cards), 3 if version == 'v3' else 2)
            self.assertEqual(cards[-1]['id'], 'U3' if version == 'v3' else 'U2')
            self.assertEqual(cards[-1]['result'], ['S4'])
            self.assertEqual(event(s, 'bind')['dropped'], [] if version == 'v3' else [[2, 'duplicate']])

    def test_conflict_requires_two_raw_disjoint_sides(self):
        b, s, r = exercise(extra=True)
        self.assertEqual(s.events[-1]['challenge'], 'conflict')
        self.assertEqual(len(r['references']), 3)
        self.assertEqual(set(b.data('supplement')['reports'][0]['lines']), {'S5'})
        self.assertEqual(b.data('write')['observations'][-1], dict(id='U4', **compact(atom(TALLY_C, 'S5', ()))))
        for rows in (
            [row(), row(text=RETURNS)],
            [row(context=['S1', 'S2']), row(result=['S4'], context=[], text=TALLY_B)],
        ):
            b, s, _ = exercise(edits={'read': lambda _: observations(*rows, challenge=True)})
            self.assertEqual(s.events[-1]['challenge'], 'missing_conflict_sides')
            self.assertNotIn('supplement', b.wires)

    def test_overlap_collision_does_not_hide_a_later_clean_conflict_side(self):
        rows = [row(context=['S1', 'S2', 'S3']), row(), row(result=['S4'], context=[], text=TALLY_B)]
        b, s, _ = exercise(edits={'read': lambda _: observations(*rows, challenge=True)})
        self.assertEqual(event(s, 'bind')['dropped'], [[2, 'duplicate']])
        self.assertEqual(s.events[-1]['challenge'], 'conflict')
        self.assertIn('supplement', b.wires)
        self.assertEqual([c['id'] for c in b.data('write')['observations']], ['U1', 'U2', 'U3'])

    def test_missing_search_still_requires_a_new_linked_query(self):
        for query, why in [
            ('carton counts independent audit', 'missing'),
            ('dock inventory', 'no_new_query'),
            ('brass spindle', 'unlinked'),
        ]:

            def change(r):
                return dict(r, search=[dict(GAP, kind='missing', query=query)])

            b, s, _ = exercise(edits={'read': change})
            self.assertEqual(s.events[-1]['challenge'], why)
            self.assertEqual('supplement' in b.wires, why == 'missing')

    def test_v3_blank_labels_remain_invalid(self):
        for key in ('comparison', 'outcome'):
            b, s, _ = exercise('off', edits={'read': lambda _: observations(dict(atom(COUNT), **{key: ' '}))})
            self.assertEqual(event(s, 'bind')['dropped'], [[1, 'blank']])
            self.assertNotIn('write', b.wires)

    def test_supplement_cannot_use_unshown_address_or_add_label(self):
        for delta in (dict(context=['S1']), dict(outcome='cartons'), dict(result=[])):

            def invalid(p):
                p['observations'][0].update(delta)
                return p

            b, s, r = exercise(extra=True, edits={'supplement': invalid})
            self.assertEqual(event(s, 'supplement')['attempt']['outcome'], 'invalid')
            self.assertEqual(s.events[-1]['incomplete'], ['supplement'])
            self.assertNotIn('S5', b.data('write')['sources'])
            self.assertEqual(len(r['sentences']), 3)
            self.assertIn('whole', b.wires)


class Admission(unittest.TestCase):
    def test_original_roles_reach_both_checks_and_render(self):
        b, s, r = exercise()
        local = {c['id']: c for c in b.data('local')['cases']}
        self.assertEqual(local['D1']['links'], [dict(unit='U1', result=['S2'], context=['S1', 'S3'])])
        self.assertEqual(
            b.data('whole')['answer']['W1'], dict(text=COUNT, links=[dict(result=['S2'], context=['S1', 'S3'])])
        )
        self.assertEqual(r['sentences'][0]['sentence1'], dict(text=COUNT, supported_citations=['1']))
        self.assertEqual(r['sentences'][2]['sentence3']['supported_citations'], ['2'])
        self.assertEqual(r['references'][0]['ref_excerpt'], ' ... '.join([TALLY, MAPPING, TOLERANCE]))
        self.assertEqual(r['references'][1]['ref_excerpt'], TALLY_B)
        self.assertEqual(s.events[-1]['delivered'], ['D1', 'D2', 'D3'])

    def test_wrong_pair_restored_only_by_its_own_vote(self):
        for vote in ('ok', 'wrong'):
            b, s, r = exercise(
                edits=dict(
                    write=lambda _: dict(sentences=[sent(SWAPPED, 'U1')]),
                    local=lambda _: dict(D1='wrong', U1=vote),
                )
            )
            self.assertEqual({c['id'] for c in b.data('local')['cases']}, {'D1', 'U1'})
            if vote == 'ok':
                self.assertEqual(list(b.data('whole')['answer']), ['W1'])
                self.assertEqual(b.data('whole')['answer']['W1']['text'], COUNT)
                self.assertEqual(s.events[-1]['recovered'], {'D1': ['U1']})
                self.assertEqual(s.answer[0]['spans'], ['11#a1', '11#a0', '11#a2'])
            else:
                self.assertEqual(s.events[-1]['status'], 'local_empty')
                self.assertNotIn('whole', b.wires)
                self.assertFalse(r['references'])

    def test_unbound_number_does_not_bypass_static(self):
        b, s, r = exercise(
            edits={'write': lambda _: dict(sentences=[sent('The east dock had 810 cartons.', 'U1')])}
        )
        self.assertIn('unlocated_number', event(s, 'static')['flags']['D1'])
        self.assertEqual([c['id'] for c in b.data('local')['cases']], ['U1'])
        self.assertEqual(b.data('whole')['answer']['W1']['text'], COUNT)
        self.assertEqual(r['sentences'][0]['sentence1']['text'], COUNT)

    def test_role_swap_requires_semantic_check_and_context_is_never_promoted(self):
        # A structurally valid false assignment can fool both checks. It is not repaired by R1.
        wrong = row(result=['S1'], context=['S2', 'S3'])
        for status in ('wrong', 'ok'):
            b, s, _ = exercise(
                edits={'read': lambda _: observations(wrong), 'local': lambda _: dict(D1=status)}
            )
            links = b.data('local')['cases'][0]['links']
            self.assertEqual(links, [dict(unit='U1', result=['S1'], context=['S2', 'S3'])])
            self.assertEqual(bool(s.answer), status == 'ok')
            self.assertEqual('whole' in b.wires, status == 'ok')

    def test_double_false_accept_can_export_swapped_arms(self):
        b, s, r = exercise(edits={'read': lambda _: observations(row(text=SWAPPED))})
        self.assertFalse(event(s, 'static')['flags'])
        self.assertEqual(b.data('whole')['answer']['W1']['text'], SWAPPED)
        self.assertEqual(r['sentences'][0]['sentence1']['text'], SWAPPED)

    def test_conflicting_sides_carry_separate_sources(self):
        cross = 'The dock inventories disagree about which dock held more cartons in April.'
        b, s, r = exercise(edits={'write': lambda _: dict(sentences=[sent(cross, 'U1', 'U3')])})
        self.assertEqual(
            b.data('whole')['answer']['W1']['links'],
            [dict(result=['S2'], context=['S1', 'S3']), dict(result=['S4'], context=[])],
        )
        self.assertEqual(s.answer[0]['spans'], ['11#a1', '11#a0', '11#a2', '22#a0'])
        self.assertEqual(r['sentences'][0]['sentence1']['supported_citations'], ['1', '2'])
        self.assertEqual([x['record_id'] for x in r['references']], ['PMID: 11', 'PMID: 22'])

    def test_incomplete_ballots_fail_closed(self):
        for stage in ('local', 'whole'):
            b, s, r = exercise(edits={stage: lambda _: {}})
            self.assertEqual(s.events[-1]['status'], 'invalid_' + stage)
            self.assertFalse(r['sentences'])
            self.assertFalse(r['references'])
            self.assertEqual(list(b.wires)[-1], stage)

    def test_no_retry_after_lost_response(self):
        for stage in ('read', 'supplement', 'write', 'local', 'whole'):
            b, s, r = exercise(extra=True, lose=stage)
            self.assertEqual(s.events[-1]['status'], stage + '_transport_or_usage')
            self.assertEqual(s.events[-1]['usage_unknown'], 1)
            self.assertEqual(s.events[-1]['reserved'], sum(CAPS[k] for k in b.wires))
            self.assertEqual(list(b.wires)[-1], stage)
            self.assertFalse(r['sentences'])

    def test_truncated_writer_only_original_alternatives(self):
        b, s, r = exercise(truncate='write', edits={'local': lambda _: dict(D1='wrong', D2='ok', D3='ok')})
        self.assertEqual(s.events[-1]['incomplete'], ['write'])
        self.assertEqual([x['text'] for x in b.data('whole')['answer'].values()], [RETURNS, TALLY_B])
        self.assertEqual([x['text'] for x in s.answer], [RETURNS, TALLY_B])
        self.assertNotIn(COUNT, r['response_str'])

    def test_no_valid_card_no_fabrication(self):
        for kwargs in (dict(truncate='read'), dict(edits={'read': lambda _: observations()})):
            b, s, r = exercise(**kwargs)
            self.assertEqual(s.events[-1]['status'], 'no_observations')
            self.assertEqual(list(b.wires), ['plan', 'screen', 'read'])
            self.assertEqual(r['response_str'], '')

    def test_unsafe_whole_and_partial_veto(self):
        for residual in ('unsafe', 'safe'):
            b, s, r = exercise(
                edits={
                    'whole': lambda _: dict(
                        decisions=dict(W1='keep', W2='keep', W3='unsupported'), residual=residual
                    )
                }
            )
            self.assertEqual(len(b.data('whole')['answer']), 3)
            if residual == 'unsafe':
                self.assertEqual(s.events[-1]['status'], 'unsafe_residual')
                self.assertFalse(r['sentences'])
            else:
                self.assertEqual(s.events[-1]['whole_rejected'], ['D3'])
                self.assertEqual([v['text'] for v in s.answer], [COUNT, RETURNS])
                self.assertEqual(len(r['references']), 1)


def measure():
    """Only serialization bytes. No conversion to tokens or time."""
    report = {}
    for extra, name in ((False, 'normal'), (True, 'conflict')):
        report[name] = {}
        for version in ('v3', 'r1'):
            b, s, rendered = exercise(version, extra=extra)
            stages = {}
            for stage, wire in b.wires.items():
                content = sum(len(m['content'].encode()) for m in json.loads(wire)['messages'])
                stages[stage] = dict(
                    request_sha256=digest(wire),
                    wire_bytes=len(wire),
                    content_bytes=content,
                    mock_reply_bytes=len(encode(b.replies[stage])),
                )
            totals = {
                k: sum(a[k] for a in stages.values())
                for k in ('wire_bytes', 'content_bytes', 'mock_reply_bytes')
            }
            report[name][version] = dict(
                summary=s.events[-1]['status'],
                reserved=s.events[-1]['reserved'],
                sentences=len(rendered['sentences']),
                render_sha256=digest(encode(rendered)),
                stages=stages,
                totals=totals,
            )
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    if sys.argv[1:] == ['--measure']:
        measure()
    else:
        unittest.main()
