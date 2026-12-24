"""Toy-only fresh State and Reader gate tests. Never read archive data or run retrieval."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from scripts import fast_h1_gate_04 as g


ATTEST = g.digest(b'external independent toy witness')


def make_doc(k, score, pids):
    d = g.pipeline.Harness._stub(k, 'PMC' + k)
    d.update(pmid=k, abstract='Alpha alpha. Beta beta.', title='Marker ' + k, rrf=.031,
             rounds={'0': score}, passages={'PMC' + k + ':' + pid: dict(section='y', kind='z', text='Line ' + pid + '.')
                                           for pid in pids})
    return d


def toy(*, changed=True, unknown=True):
    qid = 'toy'
    question = 'Alpha?'
    docs = {'101': make_doc('101', .05, ['a']), '102': make_doc('102', .04, ['c', 'd'])}
    retrieve = dict(stage='retrieve', seconds=.5, usage=None, tag='initial', round=0, queries=['alpha', question],
                    new_docs=2, total_docs=2, dense_hits=[], rerank=dict(keys=['101', '102'], logits=[.4, .2], seconds=.1),
                    top=[('101', .05), ('102', .04)])
    initial = g.base.project(qid, question, deepcopy(docs), retrieve, 2)
    history = deepcopy(docs)
    if unknown:
        history['101']['rrf'] += .052
        history['101']['rounds']['1'] = .01
        history['101']['passages']['PMC101:b'] = dict(section='x', kind='y', text='Later.')
    restricted = g.base.project(qid, question, history, retrieve, 2)
    replies = [dict(value=v, prompt=10, completion=5, finish='stop') for v in
               (dict(queries=['alpha'], facets=['Alpha'], min_year=None), dict(reports=['D2' if changed else 'D1']))]
    packets, saved = g.base.first_packets(initial, replies)
    prefix = tuple(dict(qid=qid, tag=tag, ordinal=i, raw=packets[i - 1], request_sha256=g.digest(packets[i - 1]),
                        value_sha256=g.pin(r['value']), ticket='toy-' + str(i), **r)
                   for i, (r, tag) in enumerate(zip(replies, ('fast_plan', 'fast_screen')), 1))
    for i, j in ((0, 0), (3, 1)):
        saved['events'][i]['usage']['ticket'] = prefix[j]['ticket']
    new = g._capture(restricted, prefix, g.candidate(), True)
    ref = g._Ref(restricted, prefix, saved['events'], saved['plan'], saved['rounds'], g.digest(packets[2]),
                 g.digest(new['raw']), g._bounds(restricted, history))
    bundle = g.Bundle({qid: ref}, dict(epoch=g.pin('toy')))
    # A new State from pre-cut toy data, with no reference to the later history.
    s = bundle.empty(qid)
    s.docs = docs
    s.events = deepcopy(saved['events'][:2])
    s.events[0]['usage'].pop('ticket')
    s.events[0]['seconds'] += .1
    s.events[1]['rerank']['seconds'] += .2
    s.plan = deepcopy(saved['plan'])
    s.rounds = deepcopy(saved['rounds'])
    return bundle, s


def check(bundle, state, proof=ATTEST):
    return bundle.gate('toy', state, provenance_sha256=proof)


class TestFresh(unittest.TestCase):
    def test_unknown_stays_unknown_and_snapshot_is_complete(self):
        b, s = toy()
        before = g.wire(vars(s))
        frozen = check(b, s)
        self.assertEqual(before, frozen.snapshot)
        self.assertEqual(g.wire(vars(s)), before)
        self.assertEqual(g.digest(before), frozen.report['snapshot_sha256'])
        self.assertEqual(len(frozen.report['historical_unknown']), 2)
        self.assertEqual(frozen.report['origin'], 'fresh_retrieval')
        self.assertTrue(frozen.report['external_attestation_required'])
        self.assertFalse(frozen.report['historical_complete_equality_certified'])
        self.assertFalse(frozen.report['origin_independently_verified_by_gate'])
        self.assertFalse(frozen.report['dispatch_authorized'])
        self.assertNotEqual(frozen.treatment, frozen.control)
        self.assertEqual(check(b, s), frozen)
        s.docs['101']['rrf'] += .001
        s.docs['101']['passages']['PMC101:a']['text'] = 'Another admissible unknown.'
        other = check(b, s)
        self.assertEqual(other.treatment, frozen.treatment)
        self.assertNotEqual(other.report['seal_sha256'], frozen.report['seal_sha256'])
        self.assertEqual(frozen.snapshot, before)
        self.assertEqual(len(other.report['historical_unknown']), 2)

    def test_unchanged_and_changed_without_missing_fields(self):
        for changed in (True, False):
            b, s = toy(changed=changed, unknown=False)
            frozen = check(b, s)
            self.assertEqual(frozen.treatment != frozen.control, changed)
            self.assertEqual(frozen.report['historical_unknown'], [])
            self.assertFalse(frozen.report['historical_complete_equality_certified'])
            s.events[0]['usage']['ticket'] = 'toy-1'
            self.assertEqual(check(b, s).treatment, frozen.treatment)

    def test_empty_and_prefix_are_fresh_without_reader(self):
        b, s = toy()
        p = b.prefix('toy')
        self.assertEqual([x['tag'] for x in p], ['fast_plan', 'fast_screen'])
        p[0]['value']['queries'].clear()
        self.assertNotEqual(p, b.prefix('toy'))
        a = b.empty('toy')
        a.docs.update(s.docs)
        self.assertEqual(b.empty('toy'), g.pipeline.State('toy', s.question))
        self.assertIs(g.candidate().State, g.pipeline.State)
        self.assertIsNot(g.candidate(), g.fast_core)

    def test_missing_and_different_provenance(self):
        b, s = toy()
        for proof in ('0' * 64, '', 'xx', None, ATTEST.upper()):
            with self.assertRaises(g.Unknown):
                check(b, s, proof)
        a = check(b, s)
        other = check(b, s, g.digest(b'different'))
        self.assertEqual(a.snapshot, other.snapshot)
        self.assertNotEqual(a.report['seal_sha256'], other.report['seal_sha256'])

    def test_reject_bad_cut_or_identity(self):
        b, s = toy()
        for name, value in [('qid', 'other'), ('question', 'other'), ('events', s.events + [{}]),
                            ('rounds', s.rounds + [{}]), ('docs', dict(reversed(list(s.docs.items())))),
                            ('answer', [{}]), ('evidence', ['id']), ('done', ['x']), ('spans', {'x': {}}),
                            ('plan', dict(reversed(list(s.plan.items())))), ('more', [])]:
            with self.subTest(name=name), self.assertRaises(g.Unknown):
                x = deepcopy(s)
                setattr(x, name, value)
                check(b, x)
        with self.assertRaises(g.Unknown):
            check(b, vars(s))

    def test_all_observables_except_elapsed_are_locked(self):
        b, s = toy()
        for path, value in [((0, 'result', 'queries'), []), ((0, 'usage', 'ticket'), 'foreign'),
                            ((0, 'usage', 'prompt'), 2), ((0, 'attempt', 'request_sha256'), ATTEST),
                            ((1, 'queries'), ['reordered']), ((1, 'rerank', 'keys'), ['102', '101']),
                            ((1, 'rerank', 'logits'), [.41, .2]), ((1, 'dense_hits'), ['extra']),
                            ((1, 'top'), []), ((1, 'new_docs'), 3), ((1, 'seconds'), -1),
                            ((1, 'rerank', 'seconds'), float('nan')), ((1, 'other'), True)]:
            with self.subTest(path=path), self.assertRaises(g.Unknown):
                x = deepcopy(s)
                target = x.events
                for k in path[:-1]:
                    target = target[k]
                target[path[-1]] = value
                check(b, x)

    def test_known_fields_and_late_contamination(self):
        b, s = toy()
        known = s.docs['102']['passages']
        for key, field, value in [('101', 'rrf', .031 + .052), ('101', 'rrf', None), ('101', 'rrf', True),
                                  ('101', 'rounds', {'0': .05, '1': .01}), ('102', 'rounds', {'0': .041}),
                                  ('102', 'rrf', .03), ('102', 'pub_types', ['x']), ('101', 'title', 'other'),
                                  ('102', 'passages', dict(reversed(list(known.items())))),
                                  ('101', 'passages', {'PMC101:b': next(iter(known.values()))}),
                                  ('101', 'passages', {'PMC101:a': {}}), ('101', 'extra_field', None)]:
            with self.subTest(key=key, field=field), self.assertRaises(g.Unknown):
                x = deepcopy(s)
                x.docs[key][field] = value
                check(b, x)

    def test_wire_equivalent_wrong_runtime_types(self):
        b, s = toy()
        original = g.wire(vars(s))
        s.docs['101']['rounds'] = {0: .05}
        self.assertEqual(g.wire(vars(s)), original)
        with self.assertRaisesRegex(g.Unknown, 'non_string_key'):
            check(b, s)
        s.docs['101']['rounds'] = {'0': .05}
        s.evidence = ()
        self.assertEqual(g.wire(vars(s)), original)
        with self.assertRaisesRegex(g.Unknown, 'unexpected_tuple'):
            check(b, s)

    def test_bad_screen_and_wrong_treatment_pin(self):
        b, s = toy()
        ref = b._refs['toy']
        bad = b.prefix('toy')
        bad[1]['value']['reports'] = ['D1']
        for r in (replace(ref, prefix=bad), replace(ref, treatment_sha=ATTEST), replace(ref, control_sha=ATTEST)):
            with self.assertRaises((g.Unknown, g.fast_core.Stop)):
                g._gate(r, s, ATTEST, 'toy')

    def test_new_schema_path_and_untouched_bytes(self):
        b, _ = toy()
        ref = b._refs['toy']
        old = g._capture(ref.first, ref.prefix, g.fast_core, False)
        new = g._capture(ref.first, ref.prefix, g.candidate(), True)
        for field in ('context', 'result'):
            body = json.loads(new['raw'])
            fields = body['response_format']['json_schema']['schema']['properties']['observations']['items']['properties']
            fields[field]['items']['enum'].reverse()
            with self.assertRaisesRegex(g.Unknown, 'nonlocal_change'):
                g._projection(ref.first, old, dict(new, raw=g.wire(body)))
        with self.assertRaisesRegex(g.Unknown, 'nonlocal_change'):
            g._projection(ref.first, old, dict(new, raw=new['raw'] + b' '))
        new['aliases'] = dict(reversed(list(new['aliases'].items())))
        with self.assertRaisesRegex(g.Unknown, 'new_source_drift'):
            g._projection(ref.first, old, new)


if __name__ == '__main__':
    unittest.main()
