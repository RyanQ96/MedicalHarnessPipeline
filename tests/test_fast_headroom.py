"""No live dependencies. Entirely fictional reports about materials."""

from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from medharness import cli, fast_core as fast, fast_evidence, fast_headroom as head
from medharness.pipeline import State
from test_fast_core import Q, doc, make, gap
from test_fast_whole import Keyed


def harness(name='fast_h1'):
    h = make()
    h.cfg['fast'] = cli.load_config(Path(__file__).resolve().parents[1] / f'configs/{name}.toml')['fast']
    return h


def packed(txt='Loose rivets.\nMetal shields.', old='Quartz plate.', keys=('b',)):
    h = harness()
    s = State('syn', 'Compare alloys')
    for i, (k, raw) in enumerate([('a', txt), ('b', old), ('c', 'Small disc.')]):
        d = h._doc(doc(k, 'Panel', raw))
        d['rounds']['0'] = 1.0 / (1 + i)
        s.docs[k] = d
    s.rounds.append(dict(tag='initial'))
    # Presentation order deliberately differs from fused rank.
    s.events.append(
        dict(
            stage='fast_frontier',
            reports={'D1': 'c', 'D2': 'a', 'D3': 'b'},
            ranks={'a': 1, 'b': 2, 'c': 3},
        )
    )
    aliases = {}
    return [
        h,
        s,
        list(keys),
        aliases,
        *fast_evidence.window(h, s, list(keys), [], aliases),
        'Read.',
        {'F1': 'comparison'},
    ]


class Headroom(unittest.TestCase):
    def skip(self, args, reason):
        before = deepcopy(args[1:])
        r, v, t = head.extend(*args)
        self.assertEqual(reason, t.pop('headroom')['reason'])
        self.assertEqual((r, v, t), tuple(before[3:6]))
        self.assertEqual(before, args[1:])

    def test_complete_abstract_only_preserve_selected_order(self):
        a = packed('  Zinc \"A\". \n 測試。\n\n Zinc \"A\". ', keys=('c', 'b'))
        a[1].docs['a']['passages'] = {'X:1': dict(section='Else', text='Never show.')}
        old = deepcopy(a[1:])
        r, v, t = head.extend(*a)
        self.assertEqual(t['headroom']['added'], 'a')
        self.assertEqual(t['headroom']['screen_keys'], a[2])
        self.assertEqual(a[2], ['c', 'b'])
        self.assertEqual(r[:-1], old[3])
        self.assertEqual(list(v.values()), ['c#a0', 'b#a0', 'a#a0', 'a#a1', 'a#a2'])
        self.assertEqual(list(v), ['S1', 'S2', 'S3', 'S4', 'S5'])
        self.assertEqual(v, a[3])
        self.assertEqual(a[1].evidence, list(v.values()))
        self.assertEqual([x[1] for x in r[-1]['lines'].values()], ['Zinc "A".', '測試。', 'Zinc "A".'])
        extra = sum(
            len(json.dumps([b, c], ensure_ascii=False, separators=(',', ':')).encode()) + 18
            for c, b in r[-1]['lines'].values()
        )
        self.assertEqual(t['remaining'], old[5]['remaining'] - extra)
        self.assertTrue(all(a[1].spans[k] == sp for k, sp in old[0].spans.items()))

    def test_already_in_window(self):
        self.skip(packed(keys=('b', 'a')), 'already_selected')

    def test_never_replace_with_other_document(self):
        for txt in ('  ', None, ''):
            a = packed(txt)
            a[1].docs['a']['passages'] = {'X:0': dict(section='Table', text='Other path.')}
            self.skip(a, 'no_abstract')

    def test_missing_or_tied_head(self):
        for rank in (2, 3):
            a = packed()
            a[1].events[0]['ranks']['a' if rank == 2 else 'c'] = 2 if rank == 2 else 1
            self.skip(a, 'no_unique_head')

    def test_no_other_round_or_unknown_round(self):
        for rounds in ({'1': 0.8}, {'0': 0.1, '1': 0.9}, {}):
            a = packed()
            a[1].docs['a']['rounds'] = rounds
            self.skip(a, 'identity')
        a = packed()
        a[1].rounds.append(dict(tag='other'))
        self.skip(a, 'not_initial')
        a = packed()
        a[1].events.append(dict(stage='fast_window'))
        self.skip(a, 'not_initial')

    def test_malformed_metadata(self):
        a = packed()
        del a[1].events[0]['ranks']
        self.skip(a, 'unproven')
        a = packed()
        a[1].docs['a']['pmcid'] = a[1].docs['b']['pmcid'] = 'X'
        a[4][0]['record_id'] = 'PMID: b, PMCID: X'
        self.skip(a, 'duplicate_report')

    def test_omitted_old_report_or_large_row(self):
        for old in ('', 'q' * 19000, 'Panel.\n' + 'q' * 19000):
            a = packed(old=old)
            self.assertGreater(a[6]['remaining'], 100)
            self.skip(a, 'truncated')

    def test_unshown_passage_is_a_veto_even_with_a_complete_abstract(self):
        a = packed()
        h, s, keys = a[:3]
        s.spans.clear()
        s.docs['b'].update(pmcid='R', passages={'R:3': dict(section='Appendix', text='z' * 18501)})
        a[3] = {}
        a[4:7] = fast_evidence.window(h, s, keys, [], a[3])
        self.assertEqual(list(a[3].values()), ['b#a0'])
        self.assertEqual(a[6]['available'], 2)
        self.skip(a, 'truncated')

    def test_skip_if_selected_identity_changed_or_old_order_drifted(self):
        a = packed()
        a[1].docs['b']['pmcid'] = 'R'
        self.skip(a, 'old_report')
        a = packed(keys=('b', 'c'))
        a[4].reverse()
        self.skip(a, 'old_report')

    def test_drift_and_collisions(self):
        a = packed()
        a[1].spans['a#a0'] = {}
        self.skip(a, 'collision')
        a = packed()
        a[6]['remaining'] += 1
        self.skip(a, 'accounting')
        a = packed()
        a[1].spans['b#a0']['section'] = 'wrong'
        self.skip(a, 'old_span')
        a = packed()
        a[3]['S1'] = 'c#a0'
        self.skip(a, 'aliases')

    def test_incomplete_split_or_wrong_offset(self):
        for sid, reason in [('a#a0', 'incomplete_abstract'), ('a#a1', 'abstract_path')]:
            a = packed()
            a[0].spans_of = lambda d: [
                dict(key='a', id=sid, view='abstract', section='Abstract', text='Loose rivets.')
            ]
            self.skip(a, reason)

    def test_exact_line_and_partial_fit(self):
        cost = len(b'["","Abstract"]') + 18
        n = packed()[6]['remaining'] - cost
        self.assertEqual(head.extend(*packed('x' * n))[2]['remaining'], 0)
        self.skip(packed('x' * (n + 1)), 'line_limit')
        self.skip(packed('x' * n + '\nY.'), 'line_limit')

    def test_exact_context_and_metadata_overflow(self):
        size = head.extend(*packed())[2]['headroom']['message_bytes']
        room = 32768 - 2048 - 1088 - size
        a = packed()
        a[7] += 'p' * room
        self.assertEqual(head.extend(*a)[2]['headroom']['reason'], 'added')
        a = packed()
        a[1].docs['a']['title'] += 'p' * (room + 1)
        self.skip(a, 'context_limit')

    def test_supplement_reuses_but_does_not_reassign(self):
        a = packed()
        head.extend(*a)
        old = dict(a[3])
        d = a[1].docs['a']
        d.update(pmcid='X', passages={'X:7': dict(text='Another plate.', section='Body')})
        _, vis, sizes = fast_evidence.window(a[0], a[1], ['a'], [], a[3], supplement=True)
        self.assertEqual(sizes['line_budget'], 11500)
        self.assertEqual(vis, {'S2': 'a#a0', 'S3': 'a#a1', 'S4': 'X:7.s0'})
        self.assertEqual(a[3], {**old, 'S4': 'X:7.s0'})


class Dispatch(unittest.TestCase):
    def test_incompatible_mode(self):
        for version, value in [('fast_v2', True), ('fast_v3', 'false')]:
            h = harness(version)
            h.cfg['fast']['reader_headroom'] = value
            with self.assertRaises(ValueError):
                h.run('syn', Q, fast_backend=Keyed())

    def test_disabled_and_selected_byte_parity_and_supplement(self):
        orig = None
        for version, flag in [('fast_v3', None), ('fast_v3', False), ('fast_h1', True)]:
            h = harness(version)
            if flag is not None:
                h.cfg['fast']['reader_headroom'] = flag
            b = Keyed(gap=gap())
            with patch.object(head, 'extend', wraps=head.extend) as spy:
                s = h.run('syn', Q, fast_backend=b)
                self.assertEqual(spy.call_count, int(bool(flag)))
            self.assertTrue(s.answer)
            self.assertEqual(len(b.wires), 7)
            self.assertEqual(s.events[-1]['reserved'], 3584)
            if orig is None:
                orig = (b.wires, s.answer, s.evidence)
            self.assertEqual((b.wires, s.answer, s.evidence), orig)

    def test_eighth_report_after_seven(self):
        prefix = None
        for version in ('fast_v3', 'fast_h1'):
            h = harness(version)
            docs = [doc(str(i), 'Metal panels', 'Panel tests found cracks.') for i in range(1, 9)]
            h.pubmed.search.side_effect = lambda *_: docs
            sid = 'S8' if version == 'fast_h1' else 'S1'
            b = Keyed(
                edits=dict(
                    screen=lambda _: dict(reports=[f'D{i}' for i in range(2, 9)]),
                    read=lambda _: dict(
                        observations=[
                            dict(
                                facet='F1',
                                outcome='cracks',
                                comparison='panels',
                                result=[sid],
                                context=[],
                                text='Panel tests found cracks.',
                            )
                        ],
                        search=[],
                    ),
                    write=lambda _: dict(
                        sentences=[dict(uses=['U1'], text='Panel tests found cracks.')]
                    ),
                )
            )
            s = h.run('syn', Q, fast_backend=b)
            self.assertTrue(s.answer)
            self.assertEqual(s.events[-1]['reserved'], 2944)
            self.assertEqual(len(b.wires), 6)
            reports = b.packet('read')['reports']
            if prefix is None:
                prefix = deepcopy((b.wires['plan'], b.wires['screen'], reports))
                self.assertEqual(len(reports), 7)
            else:
                self.assertEqual((b.wires['plan'], b.wires['screen'], reports[:-1]), prefix)
                self.assertEqual(len(reports), 8)
                self.assertEqual(s.answer[0]['spans'], ['1#a0'])
                self.assertEqual(reports[-1]['record_id'], 'PMID: 1')
                self.assertEqual(b.calls['read']['max_tokens'], 1088)
