"""Offline regression at the actual Harness, schema, binding, verification and export boundaries."""
from pathlib import Path
import unittest

from medharness import cli, export
from test_fast_whole import A, B, Q, Keyed, gap, harness, run, veto


def candidate(b):
    h = harness()
    h.cfg['fast'] = cli.load_config(Path(__file__).resolve().parents[1]/'configs/fast_v3.toml')['fast']
    return h.run('fixture', Q, fast_backend=b)


def stage(s, tag, i=0):
    return [e for e in s.events if e['stage'] == 'fast_' + tag][i]


def overlap(v):
    for r in v['observations']:
        r['context'].extend(r['result'])
    return v


def modified(**fields):
    def edit(v):
        v['observations'] = [dict(v['observations'][0], **fields)]
        return v
    return edit


class ResultFirstTests(unittest.TestCase):
    def test_inert_for_normal_input_and_same_stage_limits(self):
        for query in [None, gap()]:
            a, b = [Keyed(gap=query, maximum=True) for _ in range(2)]
            ref, new = run(a), candidate(b)
            self.assertEqual(a.wires, b.wires)
            self.assertNotIn('reader_overlap', ref.events[-1])
            self.assertNotIn('normalized', stage(ref, 'bind'))
            self.assertEqual(ref.answer, new.answer)
            self.assertEqual(new.events[-1]['reserved'], 3584 if query else 2944)

    def test_only_context_intersection_removed_at_writer(self):
        a, b = [Keyed(edits={'read':overlap}) for _ in range(2)]
        ref, s = run(a), candidate(b)
        self.assertEqual(ref.events[-1]['status'], 'no_observations')
        self.assertEqual(list(a.calls), ['plan', 'screen', 'read'])
        self.assertEqual(a.wires, {t:b.wires[t] for t in a.wires})
        self.assertEqual(stage(s, 'read')['result'], stage(ref, 'read')['result'])
        self.assertEqual(stage(s, 'bind')['normalized'], [1,2,3])
        self.assertEqual(stage(s, 'bind')['addresses'], stage(ref, 'bind')['addresses'])
        for raw, unit in zip(stage(s, 'read')['result']['observations'],
                             b.packet('write')['observations'], strict=True):
            self.assertEqual(raw['result']+raw['context'][:-1], unit['result']+unit['context'])
            for k in set(raw)-{'context'}:
                self.assertEqual(unit[k], raw[k])
        self.assertEqual(b.packet('write')['observations'][0]['context'], ['S1'])
        same = Keyed()
        base = run(same)
        for tag in ('write','local','whole'):
            self.assertEqual(b.wires[tag], same.wires[tag])
        self.assertEqual(export.render(s, 'x','y'), export.render(base, 'x','y'))
        self.assertEqual(s.answer[0]['spans'], ['11#a1','11#a0','22#a0'])

    def test_never_rescue_cross_report_repeats_or_blanks(self):
        for fields, reason in [
            (dict(context=['S2','S3']), 'mixed_or_repeated'),
            (dict(result=['S2','S3'],context=['S2','S3']), 'mixed_or_repeated'),
            (dict(result=['S2','S2'],context=['S2']), 'mixed_or_repeated'),
            (dict(context=['S1','S1','S2']), 'mixed_or_repeated'),
            (dict(context=['S2','S2']), 'mixed_or_repeated'),
            (dict(context=['S2'],text=' '), 'blank'),
            (dict(context=['S2'],outcome=''), 'blank'),
            (dict(context=['S2'],comparison=' '), 'blank'),
        ]:
            with self.subTest(fields=fields):
                b = Keyed(edits={'read':modified(**fields)})
                s = candidate(b)
                self.assertEqual(stage(s, 'bind')['dropped'], [[1,reason]])
                self.assertNotIn('write', b.calls)

    def test_schema_invalid_still_excludes_entire_packet(self):
        for fields in [dict(result=[]), dict(context=['S2','S999']), dict(result=[A])]:
            b = Keyed(edits={'read':modified(**fields)})
            s = candidate(b)
            self.assertEqual(stage(s, 'read')['attempt']['outcome'], 'invalid')
            self.assertEqual(s.events[-1]['cards'], [])
            self.assertNotIn('write', b.calls)

    def test_normalization_collision_retains_first_and_exact_order(self):
        def collide(v):
            one = v['observations'][0]
            a = dict(one, result=['S2','S1'], context=['S1','S2'])
            v['observations'] = [a, dict(a,context=[]), *v['observations'][1:]]
            return v
        b = Keyed(edits={'read':collide})
        s = candidate(b)
        self.assertEqual(stage(s,'bind')['dropped'], [[2,'duplicate']])
        self.assertEqual(b.packet('write')['observations'][0]['result'], ['S2','S1'])
        self.assertEqual(s.answer[0]['spans'], ['11#a1','11#a0','22#a0'])

    def test_no_new_conflict_expansion_and_existing_search_preserved(self):
        def first(v):
            v['observations'][0]['context'].append('S2')
            return v
        def pair(v):
            first(v)
            v['observations'].insert(1, dict(v['observations'][0],context=['S1']))
            return v
        for edit, query, expected in [(first, gap('conflict'), False),
                                      (pair, gap('conflict'), True), (first, gap(), True)]:
            a, b = [Keyed(gap=query, edits={'read':edit, 'supplement':overlap}) for _ in range(2)]
            ref, s = run(a), candidate(b)
            self.assertEqual(s.events[-1]['challenge'], ref.events[-1]['challenge'])
            self.assertEqual('supplement' in b.wires, expected)
            if expected:
                self.assertEqual(a.wires['supplement'], b.wires['supplement'])
                self.assertEqual(stage(s,'bind',1)['normalized'], [1])
                self.assertEqual(s.answer[-1]['spans'], ['44#a0'])

    def test_admission_abstains_no_old_votes_or_static_bypass(self):
        def bad_write(v):
            return dict(sentences=[dict(uses=['U1'],text='There were 999 events.')])
        bad = dict(read=modified(context=['S2'],text='There were 999 events.'), write=bad_write)
        for b, status in [
            (Keyed(edits=bad), 'static_empty'),
            (Keyed(edits=dict(read=overlap,local=veto('D1','U1','U2','D2'))),'local_empty'),
            (Keyed(edits=dict(read=overlap),length='local'), 'invalid_local'),
            (Keyed(edits=dict(read=overlap),length='whole'), 'invalid_whole'),
            (Keyed(dict(decisions={'W1':'keep','W2':'unsupported'},residual='unsafe'),
                   edits=dict(read=overlap)), 'unsafe_residual')
        ]:
            s = candidate(b)
            self.assertFalse(s.answer)
            self.assertEqual(s.events[-1]['status'], status)

    def test_recovery_still_requires_both_votes(self):
        b = Keyed(edits=dict(read=overlap, local=veto('D1','U1')))
        s = candidate(b)
        self.assertEqual(s.answer[0],dict(text=B,spans=['22#a0']))
        self.assertEqual(stage(s,'whole_check')['origin'], {'W1':'U2','W2':'D2'})

    def test_unchanged_semantic_blind_spot(self):
        def invent(v):
            return dict(sentences=[dict(uses=['U1'],text='All unrelated populations improved.')])
        b = Keyed(edits={'read':overlap, 'write':invent})
        self.assertTrue(candidate(b).answer)  # Two false approvals can still export a false claim.
        reject = Keyed(edits={'read':overlap, 'write':invent, 'local':veto('D1','U1')})
        self.assertFalse(candidate(reject).answer)

    def test_bad_flag_before_budget(self):
        for patch in [dict(reader_overlap='other'),dict(reader_overlap='result_first',whole='legacy')]:
            h, b = harness(), Keyed()
            h.cfg['fast'].update(patch)
            with self.assertRaises(ValueError):
                h.run('fixture', Q, fast_backend=b)
            self.assertEqual(b.wires,{})


if __name__=='__main__':
    unittest.main()
