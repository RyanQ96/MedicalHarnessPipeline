"""Synthetic shelf inventory only; no audit(), historical files, index or provider."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from scripts import lean_warrant_04 as m


def fixture():
    doc = m.pipeline.Harness._stub('101', 'PMC101')
    doc.update(pmid='101', title='Shelf', abstract='The shelf holds crates. Spare bins are blue.',
               rounds={'0': .03}, rrf=.07)
    q = 'Where are the crates?'
    plan = dict(queries=['crates'], facets=['shelf'], min_year=None)
    initial = dict(tag='initial', queries=['crates', q])
    event = dict(stage='retrieve', seconds=.1, usage=None, **initial, round=0, new_docs=1, total_docs=1)
    s = m.pipeline.State('shelf', q, plan=plan, docs={'101':doc}, rounds=[initial], events=[{},event])
    env = m.OnlyInitial(m.config(), m.wire(vars(s)))
    prefix = []
    def stop(tag,raw):
        if tag == 'read':
            raise m.r.AtReader(raw, deepcopy(vars(env.live)))
        reply = dict(prompt=12,completion=4,finish='stop',value=plan if tag=='plan' else dict(reports=['D1']))
        prefix.append(m.wire(dict(stage=tag,ticket='toy-'+tag,request_sha256=m.sha(raw),response=reply)))
        return reply
    try:
        m.base.compact.run(env, s.qid, q, backend=stop)
    except m.r.AtReader as end:
        old, live = end.args
    else:
        raise AssertionError('no boundary')
    for i, tag in ((0,'plan'), (3,'screen')):
        live['events'][i]['usage']['ticket'] = 'toy-' + tag
    s.events = live['events'][:2]
    before = m.wire(live)
    receipt = dict(prefix_sha256=[m.sha(p) for p in prefix],before_read_sha256=m.sha(before))
    return m.Boundary(m.wire(vars(s)), before, tuple(prefix), old, receipt)


class Inventory(unittest.TestCase):
    def test_system_only(self):
        seed = fixture()
        before, new = m.capture(m.compact,m.config(),seed)
        self.assertEqual(before, seed.before_read)
        info = m.differential(seed.treatment, new)
        self.assertEqual(len(new)-len(seed.treatment),503)
        self.assertEqual(info['wire_new'],len(new))
        for field in ('system','user','schema','cap','gap'):
            v = json.loads(new)
            if field == 'system': v['messages'][0]['content'] = m.base.compact.READ_POINTERS
            if field == 'user': v['messages'][1]['content'] += ' '
            if field == 'schema': v['response_format']['json_schema']['schema']['required'].reverse()
            if field == 'cap': v['max_tokens'] -= 1
            if field == 'gap': v['messages'][0]['content'] = v['messages'][0]['content'][:-1]
            with self.subTest(field=field), self.assertRaises(m.r.Blocked):
                m.differential(seed.treatment, m.wire(v))

    def test_reject_excess_or_reordered_votes_and_drift(self):
        seed = fixture()
        for prefix in (seed.prefix[::-1], seed.prefix[:1], seed.prefix + (seed.prefix[-1],)):
            with self.assertRaises(m.r.Blocked):
                m.replay_prefix(replace(seed,prefix=prefix))
        live = m.pipeline.State(**json.loads(seed.before_read))
        live.events[3]['usage']['ticket'] = 'other'
        with self.assertRaises(m.r.Blocked): m.check_before_read(seed,live)
        live = m.pipeline.State(**json.loads(seed.before_read))
        live.evidence.reverse()
        with self.assertRaises(m.r.Blocked): m.check_before_read(seed,live)

    def test_unmodified_core_propagates_batch_stop(self):
        seed = fixture()
        env = m.OnlyInitial(m.config(),seed.initial)
        prefix = m.replay_prefix(seed)
        started, sent = [], []
        query = 'spare crates'
        def backend(tag,raw):
            sent.append(tag)
            if tag != 'read': return prefix(tag,raw)
            return dict(prompt=20, completion=5, finish='stop', value=dict(observations=[],
                        search=[dict(kind='missing', facet='F1', need='stock', query=query)]))
        with self.assertRaises(m.ExpansionRequired) as stop:
            for _ in range(2):
                started.append(True)
                m.compact.run(env,'shelf','Where are the crates?',backend=backend)
        exc = stop.exception
        self.assertIs(exc.state,env.live)
        self.assertEqual((exc.tag,exc.rrf_k,exc.queries), ('SEARCH_EXPANDED',20,[query]))
        self.assertEqual(exc.request_sha256, m.pin(dict(qid='shelf',tag=exc.tag,rrf_k=20,queries=[query])))
        self.assertEqual(exc.state.events[-2]['result']['search'][0]['query'], query)
        self.assertEqual((len(started),len(exc.state.rounds),sent), (1,1,['plan','screen','read']))
        self.assertFalse(isinstance(exc,Exception))

    def test_invalid_retrieval_not_a_natural_trigger(self):
        env = m.OnlyInitial(m.config(),fixture().initial)
        with self.assertRaises(m.InvalidRetrieval):
            env.retrieve(m.pipeline.State('other','?'), ['unbound'], 'SEARCH_EXPANDED', 20)


if __name__ == '__main__':
    unittest.main()
