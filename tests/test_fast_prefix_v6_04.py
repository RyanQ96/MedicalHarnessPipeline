"""Offline adversarial tests. No historical data, indexes, or HTTP used here."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sys
from threading import Barrier
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import fast_prefix_v6_04 as pf


def data(qid, batch, tags):
    rows = []
    for n, tag in enumerate(tags, 1):
        raw = pf.encode([qid, tag, batch]).encode()
        value = {'answer': [batch, qid, tag]}
        index = pf.IDS.index(qid) * 10 + n
        rows.append(dict(qid=qid, ordinal=n, batch=batch, index=index, ticket=f'{batch}-{index}',
                         model=pf.QWEN, tag=tag, request_sha256=pf.digest(raw), raw=raw,
                         value_sha256=pf.digest(pf.encode(value).encode()), value=value, prompt=8, completion=2,
                         finish='stop', error=None, dispatched=True, request_known=True,
                         usage_known=True, replayable=True))
    return rows


def fixture(qid):
    changed = qid in pf.INCREMENTAL
    old = data(qid, 'old', pf.prefix_tags(qid) + ([] if qid == pf.IDS[1] else pf.SUFFIX))
    new = data(qid, 'new', pf.SUFFIX if changed else [])
    cut = len(pf.prefix_tags(qid)) if changed else len(old)
    decision = dict(qid=qid, full_reuse=not changed, prefix=list(map(pf.reference, old[:cut])),
                    invalidated=[r['ticket'] for r in old[cut:]],
                    branch={'next_sha256': new[0]['request_sha256']} if new else None)
    return old, new, decision


def assemble(qid, parts):
    return pf.assemble(qid, *parts, ('old', 'new'))


class LineageTests(unittest.TestCase):
    def test_all_six_with_distinct_ordinal_spaces(self):
        calls = [assemble(q, fixture(q)) for q in pf.IDS]
        self.assertEqual(sum(map(len, calls)), 37)
        self.assertEqual(sum(len(pf.prefix_tags(q)) for q in pf.IDS), 19)
        for qid, rows in zip(pf.IDS, calls, strict=True):
            suffix = rows[-3:]
            self.assertEqual([r['tag'] for r in suffix], pf.SUFFIX)
            if qid in pf.INCREMENTAL:
                self.assertEqual([r['ordinal'] for r in suffix], [1, 2, 3])
                self.assertEqual([r['batch'] for r in suffix], ['new'] * 3)
            else:
                self.assertEqual([r['batch'] for r in suffix], ['old'] * 3)
            with self.assertRaisesRegex(pf.Unknown, 'illegal_prefix'):
                pf.Prefix(rows)

    def test_no_old_suffix_substitution_missing_or_foreign_tickets(self):
        q = pf.IDS[0]
        old, fresh, d = fixture(q)
        for bad in ([], old[-3:], fresh[:-1], fresh[::-1], fixture(pf.IDS[1])[1],
                    [fresh[0], old[-2], fresh[2]], [fresh[0], fresh[0], fresh[2]]):
            with self.assertRaises(pf.Unknown):
                assemble(q, (old, bad, d))
        with self.assertRaises(pf.Unknown):
            assemble(q, (old, fresh, dict(d, invalidated=[])))
        with self.assertRaises(pf.Unknown):
            assemble(q, (old, fresh, dict(d, branch={'next_sha256': 'not-the-request'})))
        q = pf.IDS[5]  # an original rejection cannot buy a replacement V3 vote
        a, _, c = fixture(q)
        with self.assertRaises(pf.Unknown):
            assemble(q, (a, data(q, 'new', pf.SUFFIX), c))

    def test_ticket_or_raw_drift_is_not_a_scientific_branch(self):
        q = pf.IDS[1]
        for field, bad in [('raw', b'changed'), ('ordinal', 2), ('error', 'failed'), ('qid', pf.IDS[0]),
                           ('finish', 'length'), ('dispatched', False), ('usage_known', False),
                           ('replayable', False), ('request_known', False), ('ticket', 'old-1')]:
            with self.subTest(field=field):
                old, new, d = fixture(q)
                new[0][field] = bad
                with self.assertRaises(pf.Unknown):
                    assemble(q, (old, new, d))

    def test_mandatory_supplement_and_closed_prefix(self):
        q = pf.IDS[4]
        rows = assemble(q, fixture(q))[:-3]
        with self.assertRaises(pf.Unknown):
            pf.Prefix(rows[:-1])
        for tag, raw in [('plan', rows[0]['raw'] + b' '), ('screen', rows[0]['raw']),
                         ('plan', fixture(pf.IDS[0])[0][0]['raw'])]:
            p = pf.Prefix(rows)
            with self.assertRaises(pf.Unknown):
                p(tag, raw)
            with self.assertRaises(pf.Unknown):
                p('plan', rows[0]['raw'])
            self.assertFalse(p.complete)

    def test_concurrent_frozen_has_no_access_to_historical_answers(self):
        forks, snapshots = {}, {}
        for q in pf.IDS:
            view = pf.retrieval_view(dict(qid=q, question=q, docs={}, rounds=[], answer=['forbidden'], events=[]))
            rows = assemble(q, fixture(q))
            snapshots[q] = (view, rows[:-3], b'expected')
            forks[q] = dict(next_raw=b'expected')
        b = pf.Bundle({}, forks, snapshots)
        barrier = Barrier(6, timeout=5)

        def replay(q):
            h, prefix, raw = b.frozen(q)
            self.assertEqual(raw, b'expected')
            self.assertEqual(set(h.trace), {'qid', 'question', 'docs', 'rounds'})
            self.assertEqual(h.cfg['fast']['reader_overlap'], 'result_first')
            h.trace['docs']['local'] = q
            barrier.wait()
            for row in snapshots[q][1]:
                value = prefix(row['tag'][5:], row['raw'])['value']
                self.assertEqual(value['answer'][1], q)
                value.clear()
                self.assertIn('answer', row['value'])
            self.assertTrue(prefix.complete)
            self.assertNotIn('local', b.frozen(q)[0].trace['docs'])
            with self.assertRaises(pf.Unknown):
                prefix('write', b'expected')
            return len(prefix.used)
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(replay, pf.IDS)), 19)

    @staticmethod
    def wire():
        cards = [dict(id='U1', facet='F1', outcome='α', comparison='x', result=['S3', 'S1'],
                      context=['S2'], text='first'),
                 dict(id='U2', facet='F1', outcome='β', comparison='y', result=['S1'],
                      context=[], text='second')]
        payload = dict(question='Which "dose"?\nα β', observations=cards,
                       sources={'S2': {'text': 'second'}, 'S1': {'text': 'first'}, 'S3': {'text': 'third'}})
        return dict(model=pf.QWEN, max_tokens=832, messages=[dict(role='system', content=pf.fast_core.WRITE),
                    dict(role='user', content=pf.encode(payload))], seed=0, schema=['U1', 'U2'])

    def test_address_order_and_unchanged_question_sources_system(self):
        body = self.wire()
        previous = pf.encode(body).encode()
        wire = pf.address_projection(previous)
        new = json.loads(wire)
        user = json.loads(new['messages'][1]['content'])
        original = json.loads(body['messages'][1]['content'])
        for before, after in zip(original['observations'], user['observations'], strict=True):
            self.assertEqual(list(after), ['id', 'facet', 'outcome', 'comparison', 'result', 'context'])
            self.assertEqual(pf.encode(after), pf.encode({k: v for k, v in before.items() if k != 'text'}))
        self.assertEqual(pf.encode(user['sources']), pf.encode(original['sources']))
        self.assertEqual(user['question'], original['question'])
        self.assertEqual(new['messages'][0], body['messages'][0])
        self.assertEqual(pf.projection_only(previous, wire)['cards'], 2)

    def test_more_than_projection_is_never_allowed(self):
        previous = pf.encode(self.wire()).encode()
        wire = pf.address_projection(previous)
        body = json.loads(wire)
        other = deepcopy(body)
        other['messages'][0]['content'] += ' '
        variants = [previous, wire + b' ', pf.encode(other).encode(), pf.encode(dict(body, seed=1)).encode(),
                    pf.encode(dict(body, max_tokens=833)).encode(),
                    pf.encode(dict(body, schema=['U2', 'U1'])).encode(), json.dumps(body).encode()]
        for change in (lambda p: p['observations'].reverse(),
                       lambda p: p['observations'][0]['result'].reverse(),
                       lambda p: p['observations'][0].update(context=['S1'], result=['S2', 'S3']),
                       lambda p: p['observations'][0].update(text='summary'),
                       lambda p: p['observations'][1].update(facet='F2'),
                       lambda p: p['observations'][0].update(outcome='different'),
                       lambda p: p['observations'][1].update(comparison='unlabeled'),
                       lambda p: p['observations'][0].pop('comparison'),
                       lambda p: p['observations'][1].pop('facet'),
                       lambda p: p['observations'][1].pop('outcome'),
                       lambda p: p['observations'].__setitem__(0, dict(reversed(list(p['observations'][0].items())))),
                       lambda p: p['observations'][1].pop('context'),
                       lambda p: p['sources']['S1'].update(text='changed'),
                       lambda p: p.update(sources=dict(reversed(list(p['sources'].items())))),
                       lambda p: p.update(question=p['question'] + ' ')):
            trial = deepcopy(body)
            payload = json.loads(trial['messages'][1]['content'])
            change(payload)
            trial['messages'][1]['content'] = pf.encode(payload)
            variants.append(pf.encode(trial).encode())
        for changed in variants:
            with self.assertRaisesRegex(pf.Unknown, 'not_address_projection_only'):
                pf.projection_only(previous, changed)

    def test_equal_addresses_keep_distinct_conditions_and_unrelated_text(self):
        body = self.wire()
        prompt = json.loads(body['messages'][1]['content'])
        a, b = prompt['observations']
        special = 'α "quoted"\\line\n病历 ,"text":"not a field"}'
        a.update(text=special, comparison='active vs control')
        b.update(text=special, result=a['result'], context=a['context'], comparison='comparator vs placebo')
        prompt['question'] = special
        prompt['sources']['S3']['text'] = special
        body['messages'][1]['content'] = pf.encode(prompt)
        original = pf.encode(body).encode()
        projected = json.loads(pf.address_projection(original))
        user = json.loads(projected['messages'][1]['content'])
        self.assertEqual(user['question'], special)
        self.assertEqual(user['sources']['S3']['text'], special)
        self.assertEqual([o['comparison'] for o in user['observations']],
                         ['active vs control', 'comparator vs placebo'])
        for obs in user['observations']:
            self.assertNotIn('text', obs)
            for key in ('facet', 'outcome', 'comparison'):
                del obs[key]
        projected['messages'][1]['content'] = pf.encode(user)
        with self.assertRaises(pf.Unknown):
            pf.projection_only(original, pf.encode(projected).encode())

    def test_pinned_candidate_preserves_complete_cards_and_invalid_draft_fallback(self):
        module, hashes = pf.sources()
        self.assertEqual(hashes['candidate'], pf.CANDIDATE)
        self.assertEqual(module.WRITE, pf.fast_core.WRITE)
        self.assertEqual(module.CAP, pf.fast_core.CAP)
        payload = json.loads(self.wire()['messages'][1]['content'])
        cards = {o['id']: o for o in payload['observations']}
        cards['U2'].update(result=['S3', 'S1'], context=['S2'])
        original = deepcopy(cards)
        requests = []
        for core, mode in ((pf.fast_core, 'original'), (module, 'full'), (module, 'without_text')):
            h = pf.RecordedRetrieval(dict(qid='q', question=payload['question'], docs={}, rounds=[]), writer=mode)
            state = pf.pipeline.State('q', payload['question'])

            def capture(stage, raw):
                self.assertEqual(stage, 'write')
                requests.append(raw)
                return dict(prompt=10, completion=2, finish='length', value=None)

            fallback = core._compose(state, core.Budget(h, state, capture), cards, payload['sources'])
            self.assertEqual(cards, original)
            self.assertEqual([a['text'] for a in fallback], ['first', 'second'])
        self.assertEqual(requests[0], requests[1])
        self.assertEqual(pf.address_projection(requests[0]), requests[2])
        self.assertEqual(pf.projection_only(requests[0], requests[2])['cards'], 2)
        obs = json.loads(json.loads(requests[2])['messages'][1]['content'])['observations']
        self.assertEqual([o['id'] for o in obs], ['U1', 'U2'])
        self.assertEqual([o['comparison'] for o in obs], ['x', 'y'])
        self.assertEqual([o['outcome'] for o in obs], ['α', 'β'])
        self.assertTrue(all('text' not in o for o in obs))

    def test_bad_historical_cards_and_hash_rejected(self):
        for patch in (dict(result=[]), dict(result=['S9']), dict(result=['S1', 'S1']),
                      dict(context=['S1']), dict(id='U2'), dict(other=True)):
            body = self.wire()
            prompt = json.loads(body['messages'][1]['content'])
            prompt['observations'][0].update(patch)
            body['messages'][1]['content'] = pf.encode(prompt)
            with self.assertRaises(pf.Unknown):
                pf.address_projection(pf.encode(body).encode())
        with self.assertRaisesRegex(pf.Unknown, 'hash:'):
            pf.pinned(Path(__file__), '0' * 64)


if __name__ == '__main__':
    unittest.main()
