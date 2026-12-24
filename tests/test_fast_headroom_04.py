"""Synthetic-only structural counterexamples. No archive, index, or service."""
from copy import deepcopy
import unittest

from scripts import fast_headroom_04 as h


def doc(k, shared=False, abstract='Zeta line one. Gamma line two.', pids=()):
    d = h.pipeline.Harness._stub(k, 'PMC' + k)
    d.update(pmid=k, abstract=abstract, rrf=.041, rounds={'0': .021},
             passages={p: dict(section='x', kind=None, text='Marker ' + p + '.') for p in pids})
    if shared:
        d['rounds']['1'] = .018
    return d


def project(*ds, pool=None, n=None):
    n = len(ds) if n is None else n
    return h.project('slot', 'Zeta?', {d['key']: d for d in ds},
                     dict(stage='retrieve', seconds=.1, usage=None, tag='initial', queries=['alpha', 'Zeta?'],
                          round=0, total_docs=n, new_docs=n), n if pool is None else pool)


def replies():
    return [dict(prompt=10, completion=6, finish='stop', value=v) for v in
            (dict(queries=['alpha'], facets=['Zeta'], min_year=None), dict(reports=['D1']))]


def fixture():
    first = project(doc('101', pids=['PMC101:p9', 'PMC101:p1']))
    wires, saved = h.first_packets(first, replies())
    rows = [dict(qid=first.qid, tag='fast_' + tag, raw=raw, request_sha256=h.digest(raw), **response)
            for tag, raw, response in zip(('plan', 'screen', 'read'), wires, [*replies(), {}], strict=True)]
    trace = dict(**saved, docs=deepcopy(first.docs))
    for i in (0, 3):
        trace['events'][i]['usage']['ticket'] = 'fixture-' + str(i)
    return first, rows, trace


class Headroom(unittest.TestCase):
    def test_control_stops_with_no_read_reply(self):
        first, rows, trace = fixture()
        self.assertNotIn('value', rows[2])
        self.assertEqual([e['stage'] for e in trace['events']], h.INITIAL)
        got = h.verify_initial(first, rows, trace)
        self.assertTrue(got['full_initial_state_proven'])
        self.assertTrue(got['first_wire_exact'])
        self.assertEqual(got['physical_window']['selected_fulltext'], 2)
        self.assertEqual(list(first.docs['101']['passages']), ['PMC101:p9', 'PMC101:p1'])
        self.assertNotEqual(first.docs['101']['rrf'], first.docs['101']['rounds']['0'])

    def test_wire_needs_all_three_packets_and_correct_slot(self):
        first, rows, trace = fixture()
        with self.assertRaisesRegex(h.Unknown, 'need_three_wires'):
            h.verify_initial(first, rows[:-1], trace)
        for i in range(3):
            bad = deepcopy(rows)
            bad[i]['raw'] += b' '
            bad[i]['request_sha256'] = h.digest(bad[i]['raw'])
            with self.assertRaisesRegex(h.Unknown, 'byte_drift'):
                h.verify_initial(first, bad, trace)
        rows[2]['qid'] = 'other'
        with self.assertRaisesRegex(h.Unknown, 'byte_drift'):
            h.verify_initial(first, rows, trace)

    def test_alias_drift_even_with_same_bytes(self):
        first, rows, trace = fixture()
        trace['events'][4]['visible'] = dict(reversed(list(trace['events'][4]['visible'].items())))
        with self.assertRaisesRegex(h.Unknown, 'initial_event_drift'):
            h.verify_initial(first, rows, trace)

    def test_address_drift_even_with_same_bytes(self):
        first, rows, trace = fixture()
        next(iter(trace['spans'].values()))['key'] = 'other'
        with self.assertRaisesRegex(h.Unknown, 'physical_source'):
            h.verify_initial(first, rows, trace)

    def test_passage_order_not_just_dict_equality(self):
        first, rows, trace = fixture()
        d = trace['docs']['101']
        d['passages'] = dict(reversed(list(d['passages'].items())))
        self.assertEqual(trace['docs'], first.docs)
        with self.assertRaisesRegex(h.Unknown, 'full_initial_drift'):
            h.verify_initial(first, rows, trace)

    def test_opaque_late_fields_never_sourced(self):
        old = doc('101')
        shared = doc('102', True, pids=['p1', 'p2'])
        late = {'key': '103', 'rounds': {'1': .2}}
        before = project(old, shared, late, n=2)
        shared['rrf'] = 900
        shared['rounds']['1'] = 999
        shared['passages'] = {'x': object()}
        after = project(old, shared, late, n=2)
        self.assertEqual(h.first_packets(before, replies())[0], h.first_packets(after, replies())[0])
        self.assertNotIn('103', after.docs)
        self.assertEqual(after.docs['102']['rounds'], {'0': .021})
        self.assertNotIn('rrf', after.docs['102'])
        self.assertEqual(len(after.blocked), 2)
        with self.assertRaisesRegex(h.Unknown, 'unproven_passage_access'):
            after.docs['102']['passages'].items()
        with self.assertRaisesRegex(h.Unknown, 'unknown_initial_membership'):
            bool(after.docs['102']['passages'])

    def test_pool_identifies_only_presence(self):
        x, y = [doc(k, True, '', ['p1', 'p2']) for k in ('1', '2')]
        with self.assertRaisesRegex(h.Unknown, 'ambiguous_initial_pool'):
            project(x, y, pool=1)
        f = project(x, y, pool=2)
        self.assertTrue(f.docs['1']['passages'])
        self.assertFalse(project(x, y, pool=0).docs['1']['passages'])
        with self.assertRaisesRegex(h.Unknown, 'unproven_passage_access'):
            h.first_packets(f, replies())  # menu would need to inspect withheld contents

    def test_ambiguous_selected_map_denied(self):
        with self.assertRaisesRegex(h.Unknown, 'unproven_passage_access'):
            h.first_packets(project(doc('101', True, pids=['p1'])), replies())
        f = project(doc('101', True))
        self.assertEqual(f.blocked, ['unsplit_raw_rrf'])
        self.assertEqual(f.docs['101']['passages'], {})
        self.assertNotIn('rrf', f.docs['101'])

    def test_late_insertions_and_overwrites_have_same_final_map(self):
        a, b = {'p': 'old'}, {'p': 'new', 'q': 'later'}
        self.assertNotEqual(a, b)
        for m in (a, b):
            m.update(p='new', q='later')
        self.assertEqual(list(a.items()), list(b.items()))

    def test_cumulative_raw_and_rank_scores_do_not_identify_first_rrf(self):
        # Ranks 1/2 at k=60 and 41/42 at k=20 give identical denominators.
        # Swap the two contributions. A second lane fixes lexical order in both
        # rounds, leaving identical rank-only fusion and identical final totals.
        def history(reverse):
            pair = ['x', 'y'][::(-1 if reverse else 1)]
            pad = list(map(str, range(40)))
            first = h.pipeline.rrf([('b', ['x']), ('a', pair)], 60)
            second = h.pipeline.rrf([('b', pad + ['x']), ('a', pad + pair[::-1])], 20)
            def rerank(raw):
                order = sorted(raw, key=lambda k: (-raw[k], k))
                return h.pipeline.rrf([('lexical', order), ('neural', order[:2])])
            return first, {k: first.get(k, 0) + second[k] for k in second}, rerank(first), rerank(second)
        a, b = history(True), history(False)
        self.assertNotEqual(a[0], b[0])
        self.assertEqual(a[1:], b[1:])

    def test_bad_admission_order_and_mutable_schema(self):
        with self.assertRaisesRegex(h.Unknown, 'initial_insertion_order'):
            project({'key': '2', 'rounds': {'1': .3}}, doc('1'), n=1)
        with self.assertRaisesRegex(h.Unknown, 'unknown_doc_schema'):
            project(dict(doc('1'), extra=True))

    def test_strict_barrier_and_historical_expansion_gate(self):
        f = project(doc('1'))
        with self.assertRaisesRegex(h.Unknown, 'only_two_responses'):
            h.first_packets(f, [*replies(), {}])
        state = h.pipeline.State(f.qid, f.question)
        with self.assertRaisesRegex(h.Unknown, 'initial_request_drift'):
            h.InitialOnly(f).retrieve(state, list(reversed(f.retrieval['queries'])), 'initial')
        hist = h.HistoricalOnly(f, dict(rounds=[{}, dict(tag='SEARCH_EXPANDED', queries=['q'])]))
        hist.retrieve(state, f.retrieval['queries'], 'initial')
        with self.assertRaisesRegex(h.Unknown, 'new_search_forbidden'):
            hist.retrieve(state, ['q'], 'SEARCH_EXPANDED', 20)
        hist.used = 3
        with self.assertRaisesRegex(h.Unknown, 'new_search_forbidden'):
            hist.retrieve(state, ['changed'], 'SEARCH_EXPANDED', 20)


if __name__ == '__main__':
    unittest.main()
