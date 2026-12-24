"""Synthetic-only tests. No model, endpoint, real question, or live index."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import fast_prefix_g1_04 as g


def synthetic(n=2):
    s = g.pipeline.State('fixture', 'Synthetic question')
    for key in ('101', '102'):
        doc = dict(key=key, pmid=key, pmcid='PMC' + key, title='Title ' + key,
                   year=2015, passages={}, abstract='First result. Second observation. First result.')
        s.docs[key] = doc
        s.spans.update({a['id']: a for a in g.pipeline.Harness.spans_of(None, doc)})
    s.evidence = [sid for sid in s.spans if '#a' in sid]
    aliases = {f'S{i}': sid for i, sid in enumerate(s.evidence, 1)}
    cards = [dict(id=f'U{i}', result=[a], context=[]) for i, a in enumerate(aliases, 1)]
    cards += [dict(id='U7', result=['S4'], context=['S5']),
              dict(id='U8', result=['S1'], context=['S3']),
              dict(id='U9', result=['S1'], context=['S4'])]
    s.answer = [dict(text=f'Old statement {i}.', spans=[f'101#a{i % 2}']) for i in range(n)]
    origin = {f'W{i}': f'D{i}' for i in range(1, max(n, 1) + 1)}
    status = 'delivered' if n else 'unsafe_residual'
    vote = dict(decisions={w: ('keep' if n else 'unsupported') for w in origin}, residual='safe' if n else 'unsafe')
    s.events = [dict(stage='fast_local', result={d: 'ok' for d in origin.values()}),
                dict(stage='fast_whole', result=vote),
                dict(stage='fast_whole_check', origin=origin, status='checked' if n else status, **vote),
                dict(stage='fast_summary', cards=cards, aliases=aliases, status=status, empty=not n,
                     delivered=list(origin.values()) if n else [], incomplete=[], usage_unknown=0)]
    seed = g.encode(dict(metadata=dict(team_id='test', submission_id='dry'))).encode()
    line = g.render(s, seed)
    eligible, reason = g.eligibility(s)
    snap = g.Snapshot(s, line, eligible, reason, g.digest(line))
    return g.Bundle({}, {s.qid: snap})


def append(snap, spans):
    state = snap.state
    state.answer.append(dict(text='One new statement.', spans=spans))
    state.events.append(dict(stage='fast_g1_summary'))
    return g.render(state, snap.row)


class GuardTests(unittest.TestCase):
    def test_empty_and_full_are_exact_passthrough_only(self):
        for n in (0, 10):
            b = synthetic(n)
            x = b.restore('fixture')
            self.assertFalse(x.eligible)
            self.assertEqual(b.verify('fixture', x.state, x.row)['action'], 'unchanged')
            with self.assertRaises(g.Unknown):
                b.verify('fixture', x.state, x.row.rstrip())
            line = append(x, ['102#a0'])
            outcome, returned = b.review('fixture', x.state, line, links=['U4'])
            self.assertEqual((outcome['action'], outcome['reason'], returned), ('rollback', 'not_eligible', x.row))

    def test_keyed_and_local_require_actual_safe_decisions(self):
        for name, k, value in [('fast_whole_check', 'residual', 'unsafe'),
                               ('fast_whole_check', 'status', 'unsafe_residual'),
                               ('fast_summary', 'delivered', ['D2', 'D1']),
                               ('fast_local', 'result', {'D1': 'ok', 'D2': 'wrong'})]:
            x = synthetic().restore('fixture')
            g.event(x.state, name)[k] = value
            with self.assertRaises(g.Unknown):
                g.eligibility(x.state)

    def test_existing_and_new_report_allowed_only_via_own_links(self):
        for links, path in [(['U1'], ['101#a0']), (['U2'], ['101#a1']),
                            (['U7'], ['102#a0', '102#a1']),
                            (['U1', 'U7'], ['101#a0', '102#a0', '102#a1'])]:
            b = synthetic()
            x = b.restore('fixture')
            row = append(x, path)
            outcome, returned = b.review('fixture', x.state, row, links=links)
            self.assertTrue(outcome['ok'], outcome)
            self.assertEqual(returned, row)
            orig, new = json.loads(x.row), json.loads(row)
            self.assertEqual(orig['references'], new['references'][:1])
            self.assertEqual(orig['sentences'], new['sentences'][:2])
            if 'U7' in links:
                self.assertEqual(new['references'][1]['reference_id'], '2')

    def test_no_substring_same_text_id_substitution_or_article_union_credit(self):
        for links, path in [(['U3'], ['101#a2']), (['U8'], ['101#a0', '101#a2']),
                            (['U1'], ['101#a1']), (['U7'], ['102#a0']),
                            (['U7'], ['102#a1', '102#a0']), (['U9'], ['101#a0', '102#a0']),
                            (['U1', 'U1'], ['101#a0']), ([], ['101#a0']), (['U11'], ['101#a0'])]:
            b = synthetic()
            x = b.restore('fixture')
            self.assertEqual(x.state.spans['101#a0']['text'], x.state.spans['101#a2']['text'])
            row = append(x, path)
            outcome, returned = b.review('fixture', x.state, row, links=links)
            self.assertFalse(outcome['ok'], (links, path))
            self.assertEqual(returned, x.row)

    def test_no_old_state_or_rendered_row_changes(self):
        for change in (lambda s: s.answer[0].update(text='Changed.'), lambda s: s.answer.reverse(),
                       lambda s: s.answer[0].update(spans=['101#a1']),
                       lambda s: s.answer.append(deepcopy(s.answer[0])),
                       lambda s: s.docs['101'].update(title='forged'),
                       lambda s: s.spans['101#a0'].update(text='First'),
                       lambda s: s.events[1].update(result={}), lambda s: s.evidence.clear()):
            b = synthetic()
            x = b.restore('fixture')
            row = append(x, ['102#a0'])
            change(x.state)
            with self.assertRaises(g.Unknown):
                b.verify('fixture', x.state, row, links=['U4'])
        b = synthetic()
        x = b.restore('fixture')
        row = append(x, ['102#a0'])
        for edit in (lambda r: r['references'][0].update(reference_id='2'),
                     lambda r: r['references'][0].update(record_id='PMID: 102'),
                     lambda r: r['references'][0].update(ref_excerpt='First result.'),
                     lambda r: r['sentences'][0]['sentence1'].update(supported_citations=['2']),
                     lambda r: r.update(response_str=r['response_str'].replace('[1]', '[2]'))):
            bad = json.loads(row)
            edit(bad)
            with self.assertRaisesRegex(g.Unknown, 'render_mismatch'):
                b.verify('fixture', x.state, (g.encode(bad) + '\n').encode(), links=['U4'])

    def test_article_union_does_not_prove_the_original_sentence_links(self):
        s = synthetic().restore('fixture').state
        def request(tag, data):
            return dict(tag=tag, raw=g.encode(dict(messages=[{}, dict(content=g.encode(data))])).encode())
        src = {f'S{i}': dict(text=s.spans[f'101#a{i-1}']['text'], record_id=g.export.record_id(s.docs['101']))
               for i in (1, 2)}
        cases = [dict(id=f'D{i}', text=a['text'], links=[dict(unit=f'U{i}', result=[f'S{i}'], context=[])])
                 for i, a in enumerate(s.answer, 1)]
        answer = {f'W{i}': dict(text=a['text'], links=[dict(result=[f'S{i}'], context=[])])
                  for i, a in enumerate(s.answer, 1)}
        local = request('fast_local', dict(cases=cases, sources=src))
        whole = request('fast_whole', dict(answer=answer, sources=src, question=s.question))
        whole['value'] = g.event(s, 'fast_whole')['result']
        g.verify_delivered_links(s, local, whole)
        a, b = s.answer
        a['spans'], b['spans'] = b['spans'], a['spans']
        with self.assertRaisesRegex(g.Unknown, 'original_sentence_link'):
            g.verify_delivered_links(s, local, whole)

    def test_independent_state_and_epoch(self):
        b = synthetic()
        def one(i):
            x = b.restore('fixture')
            self.assertEqual(x.epoch, g.EPOCH)
            x.state.answer.clear()
            x.state.events.clear()
            return b.restore('fixture').state.answer
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual([len(x) for x in pool.map(one, range(12))], [2] * 12)
        with self.assertRaises(g.Unknown):
            b.restore('other')

    def test_real_request_order_and_origin_not_inferred_from_usage(self):
        qid = g.IDS[1]
        def calls(batch, stages):
            result = []
            for i, stage in enumerate(stages, 1):
                raw = stage.encode()
                result.append(dict(batch=batch, qid=qid, ordinal=i, index=i, ticket=f'{batch}-{i}',
                                   tag=stage, replayable=True, dispatched=True, model=g.QWEN, error=None,
                                   usage_known=True, request_known=True, value_sha256='fixture', finish='stop',
                                   raw=raw, request_sha256=g.digest(raw)))
            return result
        old = calls('old', ['fast_plan', 'fast_screen', 'fast_read'])
        new = calls('new', g.TAIL)
        prev = dict(qid=qid, full_reuse=False, prefix=[g.ref(r) for r in old], invalidated=[],
                    branch=dict(next_sha256=new[0]['request_sha256']))
        self.assertEqual(g.merge(qid, old, new, prev, ('old', 'new')), old + new)
        for bad in ([], new[::-1], calls('old', g.TAIL), [dict(new[0], qid='other'), *new[1:]],
                    [dict(new[0], raw=b'changed'), *new[1:]], [dict(new[0], usage_known=False), *new[1:]]):
            with self.assertRaises(g.Unknown):
                g.merge(qid, old, bad, prev, ('old', 'new'))


if __name__ == '__main__':
    unittest.main()
