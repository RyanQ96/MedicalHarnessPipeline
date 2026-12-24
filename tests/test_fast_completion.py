"""Synthetic G1 tests. Exercise the production Fast binding, gates and export."""

from copy import deepcopy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator

from medharness import cli, export, fast_completion as g1
from test_fast_core import doc, gap
from test_fast_whole import harness, Keyed

QUESTION = (
    'Compare cracks and leaks across the two tests. Give the counts on Quartz '
    'and Copper. What did the independent pooled report find?'
)
LINES = [
    'North observed 14 cracks with Quartz and 19 with Copper.',
    'North observed 2 leaks with Quartz and 5 with Copper.',
    'South observed 10 cracks with Quartz and 30 with Copper.',
    'South observed 6 leaks with Quartz and 9 with Copper.',
    'A pooled report found fewer cracks with Quartz than Copper.',
]
SHARED = 'Both tests showed fewer cracks and fewer leaks with Quartz than Copper.'
GROUPS = [('cracks', ['U1', 'U3']), ('leaks', ['U2', 'U4'])]
CONFIG = Path(__file__).resolve().parents[1] / 'configs'


def engine(g=True, lines=LINES):
    h = harness()
    h.cfg['fast'] = cli.load_config(CONFIG / ('fast_g1.toml' if g else 'fast_v3.toml'))['fast']
    reports = [
        doc('11', 'North', '\n'.join(lines[:2])),
        doc('22', 'South', '\n'.join(lines[2:4])),
        doc('33', 'Independent', lines[4]),
    ]
    initial = h.pubmed.search.side_effect
    h.pubmed.search.side_effect = lambda q, *args: (
        initial(q, *args) if q == 'Quartz longer follow-up' else reports
    )
    return h


def original(used=(1, 2, 3, 4), *, lines=LINES, edit=None, ballot=None, extra=None, custom=None):
    def reader(reply):
        reply['observations'] = [
            dict(
                facet='F1',
                outcome='MASK_OUTCOME',
                comparison='MASK_GROUP',
                result=['S' + str(i)],
                context=[],
                text='Hidden summary ' + str(i) + '.',
            )
            for i in range(1, 6)
        ]
        if edit:
            edit(reply['observations'])
        return reply

    def writer(reply):
        return dict(
            sentences=(
                custom
                if custom is not None
                else [dict(uses=['U' + str(i)], text=lines[i - 1]) for i in used]
            )
        )

    def supplement(reply):
        # This corpus has five first-read lines. The challenge report starts at S6.
        reply['observations'][0]['result'] = ['S6']
        return reply

    return Keyed(
        ballot, edits=dict(read=reader, supplement=supplement, write=writer), gap=extra, maximum=True
    )


def control(*args, **kwargs):
    b = original(*args, **kwargs)
    s = engine(False, kwargs.get('lines', LINES)).run('fixture', QUESTION, fast_backend=b)
    return s, b


def addition(groups=GROUPS, text=SHARED, anchor='Compare cracks and leaks'):
    return dict(
        additions=[
            dict(
                question_quote=anchor,
                outcomes=[dict(outcome=name, units=ids) for name, ids in groups],
                text=text,
            )
        ]
    )


def new_report():
    return addition([('cracks', ['U5'])], LINES[4], 'independent pooled report')


def render(s):
    return export.render(s, 'team', 'entry')


class Reply:
    def __init__(self, proposal=None, *, local=None, whole=None, fault=None):
        self.proposal = proposal if proposal is not None else addition()
        self.local = local if local is not None else dict(g1.PASS)
        self.whole, self.fault = whole, fault
        self.wires = {}

    def packet(self, stage):
        return json.loads(json.loads(self.wires[stage])['messages'][1]['content'])

    def __call__(self, stage, raw):
        assert stage in g1.CAP and stage not in self.wires
        self.wires[stage] = raw
        w = json.loads(raw)
        schema = w['response_format']['json_schema']['schema']
        Draft202012Validator.check_schema(schema)
        assert w['max_tokens'] == g1.CAP[stage] and w['model'] == g1.p.QWEN
        assert w['chat_template_kwargs'] == dict(enable_thinking=False)
        if stage == 'g1_propose':
            v = self.proposal
        elif stage == 'g1_local':
            v = self.local
        else:
            v = dict(decisions={k: 'keep' for k in self.packet(stage)['answer']}, residual='safe')
            if self.whole:
                self.whole(v)
        reply = dict(finish='stop', prompt=370, completion=w['max_tokens'], value=v)
        if self.fault and self.fault[0] == stage:
            if self.fault[1] == 'transport':
                raise TimeoutError()
            reply.update(self.fault[1])
        return reply


class Completion(unittest.TestCase):
    def setUp(self):
        self.state, self.backend = control()
        self.assertEqual(len(self.state.answer), 4)
        self.assertEqual(self.state.events[-1]['status'], 'delivered')
        self.h = engine()

    def apply(self, b, s=None):
        s = s or self.state
        ref = deepcopy(s.to_json())
        out = g1.apply(self.h, s, backend=b)
        self.assertEqual(s.to_json(), ref)
        self.assertEqual(out.events[: len(s.events)], s.events)
        audit = out.events[-1]
        self.assertEqual(audit['stage'], 'fast_g1_summary')
        self.assertEqual(audit['attempts'], len(b.wires))
        self.assertEqual(list(b.wires), list(g1.CAP)[: len(b.wires)])
        self.assertEqual(audit['reserved'], sum(g1.CAP[k] for k in b.wires))
        self.assertLessEqual(audit['reserved'], 672)
        self.assertEqual(audit['failed'], audit['status'] == 'failed')
        if audit['status'] != 'appended':
            self.assertEqual(out.answer, s.answer)
            self.assertEqual(json.dumps(render(out)), json.dumps(render(s)))
        else:
            self.assertEqual(len(b.wires), 3)
            self.assertEqual(out.answer[:-1], s.answer)
            self.assertEqual(render(out)['sentences'][:-1], render(s)['sentences'])
            self.assertEqual(
                render(out)['references'][: len(render(s)['references'])], render(s)['references']
            )
            self.assertFalse(export.verbatim_issues(out))
        return out

    def test_full_harness_and_off_bytes(self):
        for lead in (None, gap()):
            old, plain = control(extra=lead)
            off = engine(False)
            off.cfg['fast']['guarded_completion'] = False
            disabled = original(extra=lead)
            same = off.run('fixture', QUESTION, fast_backend=disabled)
            self.assertEqual(plain.wires, disabled.wires)
            self.assertEqual(render(old), render(same))
            base, b = original(extra=lead), Reply()
            out = self.h.run(
                'fixture', QUESTION, fast_backend=lambda t, w: (b if t in g1.CAP else base)(t, w)
            )
            self.assertEqual(plain.wires, base.wires)
            self.assertEqual(out.events[-1]['status'], 'appended')
            self.assertEqual(out.events[-1]['reserved'], 672)
            self.assertEqual(out.cost()['completion_tokens'], (3584 if lead else 2944) + 672)
            self.assertEqual(out.cost()['llm_calls'], 10 if lead else 9)

    def test_two_by_two_and_isolated_inputs(self):
        b = Reply()
        out = self.apply(b)
        self.assertEqual(out.events[-1]['status'], 'appended')
        self.assertEqual(out.answer[-1], dict(text=SHARED, spans=['11#a0', '22#a0', '11#a1', '22#a1']))
        self.assertEqual(render(out)['references'], render(self.state)['references'])
        self.assertEqual(render(out)['sentences'][-1]['sentence5']['supported_citations'], ['1', '2'])
        proposal = b.packet('g1_propose')
        self.assertEqual(list(proposal), ['question', 'answer', 'units', 'sources'])
        self.assertEqual([c['unit'] for c in proposal['units']], ['U1', 'U2', 'U3', 'U4', 'U5'])
        for wire in b.wires.values():
            for canary in (b'MASK_', b'Hidden summary', b'fast_summary', b'W1": "keep"'):
                self.assertNotIn(canary, wire)
        local = b.packet('g1_local')
        self.assertEqual(list(local['sources']), ['S1', 'S3', 'S2', 'S4'])
        self.assertEqual(local['existing'], LINES[:4])
        self.assertEqual(local['outcomes'], addition()['additions'][0]['outcomes'])
        answer = b.packet('g1_whole')['answer']
        self.assertEqual([r['text'] for r in answer.values()], LINES[:4] + [SHARED])
        self.assertEqual(
            answer['W5']['links'], [dict(result=[a], context=[]) for a in ('S1', 'S3', 'S2', 'S4')]
        )
        self.assertEqual(list(b.packet('g1_whole')['sources']), ['S1', 'S2', 'S3', 'S4'])

    def test_new_report_appends_one_new_reference(self):
        b = Reply(new_report())
        out = self.apply(b)
        self.assertEqual(out.events[-1]['status'], 'appended')
        self.assertEqual(list(b.packet('g1_local')['sources']), ['S5'])
        item = render(out)
        self.assertEqual(
            item['references'][-1], dict(reference_id='3', record_id='PMID: 33', ref_excerpt=LINES[4])
        )
        self.assertIn('[3].\nReferences\n', item['response_str'])
        self.assertEqual(
            item['response_str'].split('\n')[1:4], render(self.state)['response_str'].split('\n')[1:4]
        )

    def test_already_used_unit_can_supply_an_unexpressed_arm(self):
        custom = [dict(uses=['U1'], text='North observed 14 cracks with Quartz.')]
        base, _ = control(custom=custom)
        b = Reply(
            addition(
                [('Copper count', ['U1'])],
                'North observed 19 cracks with Copper.',
                'counts on Quartz and Copper',
            )
        )
        out = self.apply(b, base)
        self.assertEqual(out.events[-1]['status'], 'appended')
        self.assertEqual(out.answer[-1]['spans'], base.answer[0]['spans'])
        self.assertEqual(render(out)['references'], render(base)['references'])

    def test_whole_unit_excluded_even_for_identical_excerpt_text(self):
        lines = LINES.copy()
        lines[1] = lines[0]

        def edit(cards):
            cards[1]['result'] = ['S1']
            cards[1]['context'] = ['S2']
            cards.append(dict(cards[1], result=['S2'], context=[], text='Another.'))

        base, _ = control((1, 3, 4), lines=lines, edit=edit)
        b = Reply(dict(additions=[]))
        out = self.apply(b, base)
        self.assertEqual(out.events[-1]['excluded'], ['U2', 'U6'])
        self.assertNotIn('S2', b.packet('g1_propose')['sources'])
        self.assertNotIn('U2', out.events[-1]['offered'])
        bad = Reply(addition([('test', ['U2'])]))
        self.assertEqual(self.apply(bad, base).events[-1]['status'], 'failed')

    def test_rejected_prefix_row_does_not_reappear_in_whole(self):
        keys = {'W1': 'keep', 'W2': 'unsupported', 'W3': 'keep', 'W4': 'keep'}
        base, _ = control(ballot=dict(decisions=keys, residual='safe'))
        b = Reply(new_report())
        out = self.apply(b, base)
        self.assertEqual(out.events[-1]['status'], 'appended')
        self.assertNotIn('U2', out.events[-1]['offered'])
        self.assertEqual(
            [x['text'] for x in b.packet('g1_whole')['answer'].values()],
            [LINES[i] for i in (0, 2, 3, 4)],
        )

    def test_invalid_grouping_and_duplicate_results(self):
        def duplicate(cards):
            cards.append(dict(cards[0], text='Different gloss, same result.'))

        base, _ = control(edit=duplicate)
        for groups in [
            [('a', ['U1', 'U3']), ('b', ['U2'])],
            [('a', ['U1', 'U3']), ('b', ['U2', 'U5'])],
            [('a', ['U1', 'U3']), ('a', ['U2', 'U4'])],
            [('a', ['U1', 'U3']), ('b', ['U6', 'U4'])],
            [('a', ['U1', 'U3']), ('b', ['U1', 'U4'])],
            [('a', ['U1', 'U2'])],
            [('a', ['U1']), ('b', ['U2'])],
            [('a', ['U1', 'U3', 'U5']), ('b', ['U2', 'U4', 'U5'])],
            [('a', ['U1', 'U1'])],
        ]:
            with self.subTest(groups=groups):
                b = Reply(addition(groups))
                self.assertEqual(self.apply(b, base).events[-1]['status'], 'rejected')
                self.assertEqual(list(b.wires), ['g1_propose'])

    def test_static_rejection_and_anchor(self):
        for value in [
            addition(text=LINES[1].upper()),
            addition(text='Unbound 811 cracks.'),
            addition(text='One sentence. A second sentence.'),
            addition(text='Claim [1].'),
            addition(anchor='not in the question'),
            addition(anchor='the'),
            addition(anchor=' '),
            addition(text='Not terminated'),
        ]:
            with self.subTest(value=value):
                b = Reply(value)
                self.assertEqual(self.apply(b).events[-1]['status'], 'rejected')
                self.assertEqual(len(b.wires), 1)

    def test_local_gap_balance_and_support_are_separate(self):
        for change in [
            dict(gap='modifier'),
            dict(gap='duplicate'),
            dict(gap='unasked'),
            dict(balance='conflict'),
            dict(balance='selective'),
            dict(support='wrong'),
            dict(support='missing'),
            dict(sides='uncertain'),
        ]:
            b = Reply(local=dict(g1.PASS, **change))
            audit = self.apply(b).events[-1]
            self.assertEqual(audit['status'], 'rejected')
            self.assertIn(next(iter(change)), audit['reason'])
            self.assertNotIn('g1_whole', b.wires)

    def test_missing_endpoint_side_dose_and_methods_are_semantic_vetoes(self):
        for prop, why in [
            (addition(GROUPS[:1]), dict(sides='missing')),
            (addition([('cracks', ['U1'])]), dict(sides='missing')),
            (
                addition(text='Both tests favored high-dose Quartz for cracks and leaks.'),
                dict(sides='mismatch'),
            ),
            (
                addition(text='All children experienced fewer cracks and leaks with Quartz.'),
                dict(support='wrong'),
            ),
            (addition(text='The rates were equivalent across trials.'), dict(support='missing')),
        ]:
            b = Reply(prop, local=dict(g1.PASS, **why))
            self.assertEqual(self.apply(b).events[-1]['status'], 'rejected')
            self.assertEqual(len(b.wires), 2)
        lines = LINES.copy()
        lines[4] = 'The pooled report planned to compare cracks under Quartz and Copper.'
        base, _ = control(lines=lines)
        b = Reply(new_report(), local=dict(g1.PASS, support='missing'))
        self.assertEqual(self.apply(b, base).events[-1]['status'], 'rejected')
        self.assertEqual(b.packet('g1_local')['sources']['S5']['text'], lines[4])

    def test_any_whole_change_or_unsafe_rolls_back_everything(self):
        for edit in [
            lambda v: v['decisions'].update(W1='unsupported'),
            lambda v: v['decisions'].update(W5='unsupported'),
            lambda v: v.update(residual='unsafe'),
        ]:
            b = Reply(whole=edit)
            self.assertEqual(self.apply(b).events[-1]['status'], 'rejected')
            self.assertEqual(len(b.wires), 3)

    def test_no_op_empty_and_full(self):
        b = Reply(dict(additions=[]))
        self.assertEqual(self.apply(b).events[-1]['status'], 'abstained')
        self.assertEqual(len(b.wires), 1)
        for base in (
            control(ballot=dict(decisions={f'W{i}': 'keep' for i in range(1, 5)}, residual='unsafe'))[0],
            control((1,) * 10)[0],
        ):
            b = Reply()
            self.assertEqual(self.apply(b, base).events[-1]['status'], 'skipped')
            self.assertFalse(b.wires)

    def test_stage_failures_are_costed_and_never_look_healthy(self):
        for i, tag in enumerate(g1.CAP, 1):
            for fault in (
                'transport',
                dict(finish='length'),
                dict(completion=g1.CAP[tag] + 1),
                dict(prompt=None),
                dict(value={}),
                dict(finish='other'),
            ):
                with self.subTest(tag=tag, fault=fault):
                    b = Reply(fault=(tag, fault))
                    audit = self.apply(b).events[-1]
                    self.assertTrue(audit['failed'])
                    self.assertEqual(audit['attempts'], i)
                    self.assertEqual(
                        audit['usage_unknown'], int(fault == 'transport' or 'prompt' in fault)
                    )

    def test_trace_and_request_drift_prevent_send(self):
        for edit in (
            lambda s: s.answer[0].update(spans=['22#a0']),
            lambda s: s.events[-1]['aliases'].update(S1='11#a1'),
            lambda s: s.events[-1]['cards'][0].update(text='Edited.'),
            lambda s: s.events[-3]['attempt'].update(request_sha256='0' * 64),
            lambda s: s.events[-3]['result'].update(residual='unsafe'),
        ):
            s = deepcopy(self.state)
            edit(s)
            b = Reply()
            self.assertTrue(self.apply(b, s).events[-1]['failed'])
            self.assertFalse(b.wires)

    def test_no_accidental_prefix_or_repeat(self):
        with self.assertRaises(ValueError):
            g1.apply(self.h, self.state, backend=None)
        with self.assertRaises(ValueError):
            self.h.run('fixture', QUESTION)
        with self.assertRaises(ValueError):
            g1.apply(self.h, self.apply(Reply()), backend=Reply())

    def test_identical_input_still_vulnerable_to_two_false_passes(self):
        b = Reply(
            addition(text='Both tests showed fewer cracks and fewer leaks with Copper than Quartz.')
        )
        self.assertEqual(self.apply(b).events[-1]['status'], 'appended')

    def test_invalid_partial_whole_and_incomplete_prefix_are_failures(self):
        b = Reply(whole=lambda v: v['decisions'].pop('W1'))
        self.assertTrue(self.apply(b).events[-1]['failed'])
        state = deepcopy(self.state)
        state.events[-1]['incomplete'] = ['write']
        b = Reply()
        self.assertTrue(self.apply(b, state).events[-1]['failed'])
        self.assertFalse(b.wires)
        state = deepcopy(self.state)
        state.events[-2]['residual'] = 'unsafe'
        b = Reply()
        self.assertTrue(self.apply(b, state).events[-1]['failed'])
        self.assertFalse(b.wires)

    def test_local_only_sees_bound_result_and_context(self):
        def edit(cards):
            cards[0]['context'] = ['S2']

        base, _ = control((1, 3, 4), edit=edit)
        b = Reply(
            addition([('leaks', ['U1'])], LINES[1], 'leaks'), local=dict(g1.PASS, support='missing')
        )
        self.assertEqual(self.apply(b, base).events[-1]['reason'], 'local_support')
        local = b.packet('g1_local')
        self.assertEqual(local['candidate']['links'], [dict(unit='U1', result=['S1'], context=['S2'])])
        self.assertEqual(list(local['sources']), ['S1', 'S2'])
        self.assertNotIn('g1_whole', b.wires)

    def test_second_span_guard_independent_of_merged_excerpt(self):
        lines = LINES.copy()
        lines[1] = lines[0]
        base, _ = control((1, 3, 4), lines=lines)
        row = dict(text=SHARED, links=[dict(unit='U2', result=['S2'], context=[])])
        with self.assertRaisesRegex(ValueError, 'new span on old report'):
            g1._stage(base, row, base.events[-1]['aliases'])

    def test_one_action_no_mutation_even_on_overlong_request(self):
        # Context admission occurs before any suffix transport.
        from unittest.mock import patch
        from medharness import fast_core

        b = Reply()
        orig = fast_core.CONTEXT

        def oversized(s, rows, units, sources, budget):
            return budget.ask('g1_propose', g1.PROPOSE, dict(padding='x' * orig), {})

        with patch.object(g1, '_proposal', oversized):
            out = self.apply(b)
        self.assertTrue(out.events[-1]['failed'])
        self.assertEqual(out.events[-1]['reason'], 'g1_propose_context_bound')
        self.assertFalse(b.wires)

    def test_too_many_proposals_and_bad_addresses(self):
        for v in (
            dict(additions=addition()['additions'] * 2),
            addition([('cracks', ['X1'])]),
            addition([]),
        ):
            b = Reply(v)
            self.assertTrue(self.apply(b).events[-1]['failed'])
            self.assertEqual(list(b.wires), ['g1_propose'])

    def test_prefix_transport_failure_not_labeled_no_op(self):
        b = Reply()
        old = original()

        def fail(stage, raw):
            if stage == 'whole':
                raise TimeoutError()
            return old(stage, raw)

        base = engine(False).run('fixture', QUESTION, fast_backend=fail)
        self.assertTrue(self.apply(b, base).events[-1]['failed'])
        self.assertFalse(b.wires)

    def test_four_unit_cap_does_not_depend_on_duplicate_check(self):
        # Three reports by two outcomes, with six distinct result lines.
        units = {f'U{i}': dict(unit=f'U{i}', result=[f'S{i}'], context=[]) for i in range(6)}
        src = {f'S{i}': dict(record_id=f'R{i%3}') for i in range(6)}
        groups = [('cracks', ['U0', 'U1', 'U2']), ('leaks', ['U3', 'U4', 'U5'])]
        claim = addition(groups)['additions'][0]
        self.assertEqual(g1._inspect(self.state, claim, units, src), (None, 'unit_limit'))

    def test_reversed_report_order_keeps_exact_order_of_links(self):
        b = Reply(addition([GROUPS[0], ('leaks', ['U4', 'U2'])]))
        out = self.apply(b)
        self.assertEqual(out.answer[-1]['spans'], ['11#a0', '22#a0', '22#a1', '11#a1'])
        self.assertEqual(render(out)['references'], render(self.state)['references'])
        self.assertEqual(list(b.packet('g1_local')['sources']), ['S1', 'S3', 'S4', 'S2'])

    def test_fresh_admission_does_not_reuse_prior_local_pass(self):
        b = Reply(local=dict(g1.PASS, gap='duplicate'))
        new = self.apply(b)
        self.assertEqual(new.events[-1]['reason'], 'local_gap')
        self.assertEqual(new.events[-1]['reserved'], 480)
        self.assertEqual(new.events[-1]['metered_completion'], 480)
        self.assertEqual(new.cost()['completion_tokens'], self.state.cost()['completion_tokens'] + 480)
        self.assertFalse(new.events[-1]['failed'])
