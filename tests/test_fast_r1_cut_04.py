"""Offline inventory counterexamples. Neither the archive nor any Reader response is needed."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest

from scripts import fast_r1_cut_04 as r


def toy():
    key, question = '101', 'Where are the crates?'
    doc = r.pipeline.Harness._stub(key, 'PMC101')
    doc.update(pmid=key, title='Inventory', abstract='Red crates are on the first shelf.', rrf=.035,
               rounds={'0': .05}, passages={'PMC101:p2': dict(section='Stock', kind='shelf', text='Blue crates remain.')})
    retrieval = dict(stage='retrieve', seconds=.3, usage=None, tag='initial', round=0, queries=['crates', question],
                     new_docs=1, total_docs=1, dense_hits=[], rerank=dict(keys=[key], logits=[.2], seconds=.1),
                     top=[[key, .05]])
    template = r.pipeline.State('warehouse', question, plan=dict(queries=['crates'], facets=['stock'], min_year=None),
                                docs={key: doc}, rounds=[dict(tag='initial', queries=['crates', question])],
                                events=[{}, retrieval])
    cfg = dict(fast=dict(enabled=True, admission='qwen', whole='keyed', reader_overlap='result_first'),
               llm=dict(model=r.compact.p.QWEN, thinking=False))
    env = r.OnlyInitial(cfg, r.wire(vars(template)))
    replies = [dict(queries=['crates'], facets=['stock'], min_year=None), dict(reports=['D1'])]
    prefix = []
    def stop(tag, raw):
        if tag == 'read':
            raise r.AtReader(raw, deepcopy(env.live.events))
        response = dict(prompt=10, completion=4, finish='stop', value=replies[len(prefix)])
        prefix.append(dict(stage=tag, raw=raw, request_sha256=r.sha(raw), response=response, ticket='toy-' + tag))
        return response
    try:
        r.compact.run(env, template.qid, question, backend=stop)
    except r.AtReader as exc:
        control, events = exc.args
    else:
        raise AssertionError('no control cut')
    for i, j in ((0, 0), (3, 1)):
        events[i]['usage']['ticket'] = prefix[j]['ticket']
    template.events = events[:2]
    cfg['fast']['reader_compact'] = True
    return cfg, r.wire(vars(template)), prefix, events, control


class Inventory(unittest.TestCase):
    def test_stops_before_read_with_only_two_votes(self):
        cfg, initial, prefix, events, old = toy()
        new, before = r.fork(cfg, initial, prefix, events)
        self.assertNotEqual(old, new)
        self.assertEqual(len(json.loads(before)['events']), 5)
        self.assertFalse(json.loads(before)['answer'])
        self.assertEqual(r.compare(old, new, before)['lines'], 2)
        self.assertEqual((new, before), r.fork(cfg, initial, prefix, events))

    def test_no_old_suffix_or_reordered_votes(self):
        cfg, initial, prefix, events, old = toy()
        for bad in (prefix[::-1], prefix[:1], prefix + [dict(stage='read', raw=old)]):
            with self.assertRaisesRegex(r.Blocked, 'prefix_only'):
                r.fork(cfg, initial, bad, events)
        bad = deepcopy(prefix)
        bad[0]['raw'] += b' '
        with self.assertRaisesRegex(r.Blocked, 'missing_read_barrier'):
            r.fork(cfg, initial, bad, events)

    def test_mismatched_trace_or_ticket(self):
        cfg, initial, prefix, events, _ = toy()
        for idx in (0, 3):
            bad = deepcopy(events)
            bad[idx]['usage']['ticket'] = 'different'
            with self.assertRaises(r.Blocked):
                r.fork(cfg, initial, prefix, bad)
        with self.assertRaisesRegex(r.Blocked, 'prefix_only'):
            r.fork(cfg, initial, prefix, events + [dict(stage='fast_read')])

    def test_schema_and_payload_drift(self):
        cfg, initial, prefix, events, old = toy()
        new, before = r.fork(cfg, initial, prefix, events)
        for key in ('text', 'schema', 'budget'):
            changed = json.loads(new)
            if key == 'text':
                changed['messages'][1]['content'] += ' '
            elif key == 'schema':
                changed['response_format']['json_schema']['schema']['required'].reverse()
            else:
                changed['max_tokens'] -= 1
            with self.assertRaisesRegex(r.Blocked, 'r1_scope'):
                r.compare(old, r.wire(changed), before)

    def test_readdressing_or_source_mutation(self):
        cfg, initial, prefix, events, old = toy()
        new, before = r.fork(cfg, initial, prefix, events)
        for mode in ('span', 'alias', 'doc'):
            state = json.loads(before)
            if mode == 'span':
                next(iter(state['spans'].values()))['key'] = 'other'
            elif mode == 'alias':
                state['events'][4]['visible'] = dict(reversed(list(state['events'][4]['visible'].items())))
            else:
                state['docs']['101']['passages']['PMC101:p2']['text'] = 'Swapped.'
            with self.assertRaises(r.Blocked):
                r.compare(old, new, r.wire(state))

    def test_snapshot_drift_and_second_retrieval(self):
        cfg, initial, prefix, events, _ = toy()
        data = json.loads(initial)
        data['answer'] = ['late']
        with self.assertRaises(r.Blocked):
            r.fork(cfg, r.wire(data), prefix, events)
        env = r.OnlyInitial(cfg, initial)
        s = r.pipeline.State('warehouse', data['question'], plan=data['plan'], events=data['events'][:1])
        env.retrieve(s, data['rounds'][0]['queries'], 'initial')
        with self.assertRaisesRegex(r.Blocked, 'not_exact_initial'):
            env.retrieve(s, ['spare crates'], 'SEARCH_EXPANDED', 20)

    def test_external_seal_and_order_are_required(self):
        record = dict(initial_sha256=r.sha(b'i'), before_read_sha256=r.sha(b'b'), new=r.sha(b'n'),
                      control=r.sha(b'c'), prefix_sha256=[r.sha(b'p'), r.sha(b's')])
        cut = r.Boundary(b'i', b'b', (b'p', b's'), b'n', dict(record, seal=r.pin(record)))
        with self.assertRaisesRegex(r.Blocked, 'seal'):
            r.verify_cut(cut, r.sha(b'wrong'))
        for bad in (replace(cut, prefix=cut.prefix[::-1]), replace(cut, treatment=b'n '),
                    replace(cut, initial=b'other'), replace(cut, before_read=b'other')):
            with self.assertRaisesRegex(r.Blocked, 'cut_bytes'):
                r.verify_cut(bad, r.pin(record))


if __name__ == '__main__':
    unittest.main()
