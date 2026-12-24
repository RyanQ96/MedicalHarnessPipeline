"""Fictional crate inventory only. All votes and the added shelf are constants.

The toy witness models the three external calls. It does NOT prove origin or
provide a production trust root. No prepare(), indexes, provider or transport.
"""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from scripts import fast_h1_resume_04 as r
from scripts.fast_h1_resume_04 import g, wire, digest, pin

SLOT = 'stock'
RUN = 'inventory_0001'
PROOF = digest(b'fictional inventory fixture only')
TEXT = 'Blue bins store wooden crates.'


def stock(k, line, score, rid='0'):
    d = g.pipeline.Harness._stub(k, 'PMC' + k)
    d.update(pmid=k, title='Shelf ' + k, abstract=line, rounds={rid: score}, rrf=.031)
    return d


def inventory(unknown=True, unchanged=False):
    question = 'Where are the crates?'
    docs = {'101': stock('101', 'Red bins store steel crates.', .05), '102': stock('102', TEXT, .04)}
    initial = dict(stage='retrieve', seconds=.2, usage=None, tag='initial', round=0,
                   queries=['crates', question], new_docs=2, total_docs=2, dense_hits=[],
                   rerank=dict(keys=['101', '102'], logits=[.5, .25], seconds=.1), top=[['101', .05], ['102', .04]])
    history = deepcopy(docs)
    if unknown:
        d = history['101']
        d['rrf'] += .007
        d['rounds']['1'] = .02
        d['passages']['PMC101:x'] = dict(section='Shelf', kind='stock', text='Later stock entry.')
    restricted = g.base.project(SLOT, question, history, initial, 2)
    replies = [dict(value=v, prompt=10, completion=5, finish='stop') for v in
               (dict(queries=['crates'], facets=['crates'], min_year=None), dict(reports=['D1' if unchanged else 'D2']))]
    packets, saved = g.base.first_packets(restricted, replies)
    prefix = tuple(dict(qid=SLOT, tag=tag, ordinal=i, raw=packets[i-1], request_sha256=digest(packets[i-1]),
                        value_sha256=pin(rep['value']), ticket='prefix-' + str(i), **rep)
                   for i, (rep, tag) in enumerate(zip(replies, ('fast_plan', 'fast_screen')), 1))
    for i, j in ((0, 0), (3, 1)):
        saved['events'][i]['usage']['ticket'] = prefix[j]['ticket']
    changed = g._capture(restricted, prefix, g.candidate(), True)
    ref = g._Ref(restricted, prefix, saved['events'], saved['plan'], saved['rounds'], digest(packets[2]),
                 digest(changed['raw']), g._bounds(restricted, history))
    bundle = g.Bundle({SLOT: ref}, dict(epoch=pin(['inventory', unknown, unchanged])))
    state = bundle.empty(SLOT)
    state.docs, state.rounds, state.events, state.plan = docs, saved['rounds'], saved['events'][:2], saved['plan']
    frozen = bundle.gate(SLOT, state, provenance_sha256=PROOF)
    return bundle, frozen


def historical(f):
    return r.Historical(f.snapshot, f.control, f.treatment, PROOF)


class ToyWitness:
    def __init__(self, b, f):
        self.expected = r.verify(b, SLOT, f, RUN)
        self.claimed = False
        self.reserved = []
        self.used = {'old-reader', 'old-write'}
        self.deny = ''

    def claim(self, binding):
        if self.claimed or binding != self.expected:
            return False
        self.claimed = True
        return True

    def authorize(self, req):
        if not self.claimed or req.stage == self.deny or req.identity() in self.reserved:
            return False
        self.reserved.append(req.identity())
        return True

    def verify(self, req, receipt):
        if receipt.ticket in self.used or req.identity() != self.reserved[-1]:
            return False
        self.used.add(receipt.ticket)
        return receipt.ticket == 'inventory-new-' + str(req.ordinal)


def item(label, text):
    return dict(facet='F1', outcome='shelf', comparison='inventory', result=[label], context=[], text=text)


class FixedStock:
    def __init__(self, need=False):
        gap = dict(kind='missing', facet='F1', need='spare', query='spare crates')
        self.values = dict(read=dict(observations=[item('S1', TEXT)], search=[gap] if need else []),
                           supplement=dict(observations=[item('S3', 'Green bins store spare crates.')]),
                           write=dict(sentences=[dict(uses=['U1'], text=TEXT)]), local={'D1': 'ok'},
                           whole=dict(decisions={'W1': 'keep'}, residual='safe'))
        self.calls = []
        self.alter = lambda req, receipt: receipt
        self.change = lambda state: None
        self.empty_expansion = False

    def __call__(self, req):
        self.calls.append(req)
        if req.stage == 'expand':
            body = json.loads(req.raw)
            s = body['state']
            queries = body['queries']
            if queries != ['spare crates'] or body['rrf_k'] != 20:
                raise AssertionError('unexpected expansion')
            s['rounds'].append(dict(tag='SEARCH_EXPANDED', queries=queries))
            rank, top = {}, []
            if not self.empty_expansion:
                s['docs']['103'] = stock('103', 'Green bins store spare crates.', .06, '1')
                rank = dict(keys=['103'], logits=[.6], seconds=.1)
                top = [['103', .06]]
            s['events'].append(dict(stage='retrieve', seconds=.1, usage=None, tag='SEARCH_EXPANDED', round=1,
                                    queries=queries, new_docs=len(top), total_docs=len(s['docs']), dense_hits=[],
                                    rerank=rank, top=top))
            self.change(s)
            payload = wire(s)
            origin = 'new_retrieval'
        else:
            payload = wire(dict(prompt=18, completion=5, finish='stop', value=self.values[req.stage]))
            origin = 'new_model'
        reply = r.Receipt(req.identity(), origin, 'inventory-new-' + str(req.ordinal), digest(payload), payload)
        return self.alter(req, reply)


def setup(need=False, history=False):
    b, f = inventory(unknown=not history)
    if history:
        f = historical(f)
    w = ToyWitness(b, f)
    stock = FixedStock(need)
    return r.Continuation(b, SLOT, f, RUN, authority=w, model=stock, expand=stock), w, stock


def stages(out):
    return [a[0] for a in out.attempts]


class TestInventory(unittest.TestCase):
    def test_without_expansion_and_budget(self):
        task, witness, provider = setup()
        out = task.run()
        self.assertEqual((out.category, out.reason), ('completed', 'delivered'))
        self.assertEqual(stages(out), ['read', 'write', 'local', 'whole'])
        self.assertEqual(out.state.events[-1]['reserved'], 2944)
        self.assertEqual(len(out.state.rounds), 1)
        self.assertEqual(len(out.state.answer), 1)
        self.assertEqual(provider.calls[0].raw, task.frozen.treatment)
        self.assertEqual(digest(task.frozen.control), '0a7def25ee86bdbb32b61db37868f7c1b4cebeb445bfcef365dc492a6614f594')
        self.assertEqual(digest(provider.calls[0].raw), '81fe6e83091e27dcb2d7c583f389a3a719f7a1a8220b6dd1f3b25b0b83b60183')
        self.assertEqual(len(out.verified), 4)
        self.assertEqual(witness.expected.origin, 'fresh_retrieval')
        self.assertEqual(out.state.events[0]['usage']['ticket'], 'prefix-1')
        self.assertEqual(len(witness.reserved), 4)

    def test_natural_expansion_with_supplement(self):
        task, _, provider = setup(True)
        out = task.run()
        self.assertEqual((out.category, out.reason), ('completed', 'delivered'))
        self.assertEqual(stages(out), list(r.ORDER))
        self.assertEqual(len(out.state.rounds), 2)
        self.assertEqual(out.state.events[-1]['reserved'], 3584)
        self.assertEqual(len(out.state.events[-1]['cards']), 2)
        self.assertEqual([x.stage for x in provider.calls], list(r.ORDER))
        self.assertEqual(out.state.events[-1]['aliases']['S3'], '103#a0')
        self.assertEqual(sum(r.CAP[x] for x in stages(out) if x != 'expand'), 3072)
        for i, req in enumerate(provider.calls[1:]):
            self.assertEqual(req.previous, out.verified[i][3])

    def test_declined_or_empty_expansion_does_not_invent_read(self):
        task, _, p = setup(True)
        p.values['read']['search'][0]['query'] = 'crates'
        out = task.run()
        self.assertEqual(stages(out), ['read', 'write', 'local', 'whole'])
        self.assertEqual(out.category, 'completed')
        task, _, p = setup(True)
        p.empty_expansion = True
        out = task.run()
        self.assertEqual(stages(out), ['read', 'expand', 'write', 'local', 'whole'])
        self.assertEqual(out.category, 'completed')

    def test_historical_only_complete_no_relabel(self):
        task, w, _ = setup(history=True)
        self.assertEqual(task.run().category, 'completed')
        self.assertEqual(w.expected.origin, 'historical_initial')
        task, _, p = setup()
        task.frozen = historical(task.frozen)
        self.assertEqual(task.run().reason, 'history_incomplete')
        self.assertFalse(p.calls)
        task, _, p = setup(history=True)
        state = json.loads(task.frozen.snapshot)
        state['events'][0]['seconds'] += .5
        task.frozen = replace(task.frozen, snapshot=wire(state))
        self.assertEqual(task.run().reason, 'history_snapshot')
        self.assertFalse(p.calls)

    def test_no_backend_no_authority_no_unchanged_branch(self):
        b, f = inventory()
        self.assertEqual(r.Continuation(b, SLOT, f, RUN).run().reason, 'disabled')
        b, f = inventory(unknown=False, unchanged=True)
        with self.assertRaisesRegex(g.Unknown, 'no_first_divergence'):
            r.verify(b, SLOT, f, RUN)
        task, _, p = setup(True)
        task.expand = None
        out = task.run()
        self.assertEqual(out.category, 'technical_error')
        self.assertEqual([x.stage for x in p.calls], ['read'])

    def test_correctly_resealed_wrong_origin_not_an_attestation(self):
        task, _, p = setup()
        s = g.pipeline.State(**json.loads(task.frozen.snapshot))
        task.frozen = task.bundle.gate(SLOT, s, provenance_sha256=digest(b'other'))
        self.assertEqual(task.run().reason, 'unproven_or_spent')
        self.assertFalse(p.calls)
        task, _, p = setup()
        s = g.pipeline.State(**json.loads(task.frozen.snapshot))
        s.docs['101']['rrf'] += .001
        task.frozen = task.bundle.gate(SLOT, s, provenance_sha256=PROOF)
        self.assertEqual(task.run().reason, 'unproven_or_spent')
        self.assertFalse(p.calls)

    def test_reject_snapshot_drift_before_first_callback(self):
        for mode in ('round', 'rrf', 'order', 'answer', 'screen', 'space', 'tamper', 'seal', 'cut', 'source'):
            task, _, p = setup()
            f = task.frozen
            s = json.loads(f.snapshot)
            if mode == 'round':
                s['docs']['101']['rounds']['1'] = .02
            elif mode == 'rrf':
                s['docs']['101']['rrf'] = .031 + .007
            elif mode == 'order':
                s['docs'] = dict(reversed(list(s['docs'].items())))
            elif mode == 'answer':
                s['answer'] = [dict(text='rescue')]
            elif mode == 'screen':
                s['events'].append(dict(stage='fast_screen'))
            elif mode == 'cut':
                s['events'].pop()
            elif mode == 'space':
                f = replace(f, snapshot=f.snapshot + b' ')
            elif mode == 'tamper':
                f = replace(f, treatment=f.treatment + b' ')
            elif mode == 'seal':
                f = replace(f, report=dict(f.report, seal_sha256=PROOF))
            elif mode == 'source':
                f = replace(f, report=dict(f.report, origin='historical_initial'))
            task.frozen = replace(f, snapshot=wire(s)) if mode in ('round', 'rrf', 'order', 'answer', 'screen', 'cut') else f
            with self.subTest(mode=mode):
                self.assertEqual(task.run().category, 'technical_error')
                self.assertFalse(p.calls)

    def test_reuse_duplicate_and_out_of_order(self):
        for mode in ('old', 'prefix', 'duplicate', 'origin', 'hash', 'identity', 'wrong_stage'):
            task, _, p = setup()
            def alter(req, rec):
                if req.stage != 'write':
                    return rec
                return replace(rec, **{'old': dict(ticket='old-write'), 'prefix': dict(ticket='prefix-2'),
                                     'duplicate': dict(ticket='inventory-new-1'), 'origin': dict(origin='historical'),
                                     'hash': dict(payload_sha256=PROOF), 'identity': dict(identity=PROOF),
                                     'wrong_stage': dict(identity=p.calls[0].identity())}[mode])
            p.alter = alter
            out = task.run()
            self.assertEqual(out.category, 'technical_error')
            self.assertIsNone(out.state)
            self.assertEqual(stages(out), ['read', 'write'])
            self.assertEqual(len(out.verified), 1)

    def test_invalid_expanded_state(self):
        for change in (lambda s: s['docs']['101'].update(rrf=.7), lambda s: s['rounds'].reverse(),
                       lambda s: s['docs']['103']['rounds'].update({'0': .1}),
                       lambda s: s['events'][-1].update(top=[]), lambda s: s['events'][0].update(seconds=42),
                       lambda s: s['spans'].clear(), lambda s: s['answer'].append({'text': 'extra'})):
            task, _, p = setup(True)
            p.change = change
            out = task.run()
            self.assertEqual(out.category, 'technical_error')
            self.assertEqual(stages(out), ['read', 'expand'])

    def test_safe_stops_cannot_be_rescued(self):
        for stage, value, status in [('read', dict(observations=[], search=[]), 'no_observations'),
                                     ('local', {'D1': 'wrong'}, 'local_empty'),
                                     ('whole', dict(decisions={'W1': 'unsupported'}, residual='empty'), 'whole_empty'),
                                     ('whole', dict(decisions={'W1': 'keep'}, residual='unsafe'), 'unsafe_residual')]:
            task, _, p = setup()
            p.values[stage] = value
            out = task.run()
            self.assertEqual((out.category, out.reason), ('safety_rejection', status))
            self.assertEqual(out.state.answer, [])
            self.assertEqual(stages(out)[-1], stage)
            self.assertEqual(task.run().reason, 'already_spent')
            self.assertEqual(len(p.calls), len(out.attempts))

    def test_failed_transport_inconsistent_ballot_and_denial(self):
        task, _, p = setup()
        def broken(*args):
            raise OSError('do not retry')
        p.alter = broken
        out = task.run()
        self.assertEqual(out.category, 'technical_error')
        self.assertEqual(stages(out), ['read'])
        self.assertFalse(out.verified)
        task, _, p = setup()
        p.values['whole']['residual'] = 'empty'
        self.assertEqual(task.run().category, 'technical_error')
        task, w, p = setup()
        w.deny = 'read'
        self.assertEqual(task.run().category, 'technical_error')
        self.assertFalse(p.calls)

    def test_terminal_ledger_rechecks_realized_attempts(self):
        task, _, _ = setup(True)
        out = task.run()
        self.assertEqual(out.category, 'completed')
        for field in ('usage', 'result', 'budget', 'order'):
            s = deepcopy(out.state)
            e = next(e for e in s.events if e['stage'] == 'fast_read')
            if field == 'usage':
                e['usage']['completion'] += 1
            if field == 'result':
                e['result']['observations'] = []
            if field == 'budget':
                s.events[-1]['reserved'] -= 1
            if field == 'order':
                e['stage'] = 'fast_supplement'
            with self.subTest(field=field), self.assertRaises(g.Unknown):
                task._reconcile(s)

    def test_expansion_cannot_swap_old_metadata_or_new_ticket(self):
        task, _, p = setup(True)
        p.change = lambda s: s['docs']['101'].update(title='replaced', rrf=.05, rounds={'0': .05, '1': .01})
        self.assertEqual(task.run().reason, 'expanded_identity')
        task, _, p = setup(True)
        p.alter = lambda req, reply: replace(reply, origin='new_model') if req.stage == 'expand' else reply
        out = task.run()
        self.assertEqual(out.reason, 'receipt_binding')
        self.assertEqual(stages(out), ['read', 'expand'])

    def test_single_use_across_instances_and_invalid_response(self):
        task, w, p = setup()
        p.values['write'] = {'sentences': []}
        out = task.run()
        self.assertEqual((out.category, out.reason), ('technical_error', 'invalid_reply'))
        self.assertEqual(stages(out), ['read', 'write'])
        self.assertEqual(task.run().reason, 'already_spent')
        clone = r.Continuation(task.bundle, SLOT, task.frozen, RUN, authority=w, model=p, expand=p)
        self.assertEqual(clone.run().reason, 'unproven_or_spent')
        self.assertEqual(len(p.calls), 2)


if __name__ == '__main__':
    unittest.main()
