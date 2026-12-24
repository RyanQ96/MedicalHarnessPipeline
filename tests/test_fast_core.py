"""Offline fixtures only. Use production dispatch, admission, retrieval and rendering."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from jsonschema import Draft202012Validator

from medharness import cli, export, fast_core as fast, fast_evidence as evidence
from medharness.pipeline import Harness, State


Q = 'Compare seal failure with Quartz versus Copper in adults, including the pooled estimate.'
A = 'In adults, Quartz reduced seal failures to 12% versus 20% with Copper.'
B = 'In a second study, failure rates were 17% on Quartz and 16% on Copper.'
P = 'A pooled analysis of two trials found no significant difference in failure rates.'
CONFIG = Path(__file__).resolve().parents[1] / 'configs/fast_v1.toml'


def doc(k, title, text):
    return dict(pmid=k, title=title, year=2023, abstract=text, authors=[])


REPORTS = [
    doc('11', 'Quartz versus Copper', 'Adults received Quartz or Copper.\n' + A),
    doc('22', 'Other randomized comparison', B),
    doc('33', 'Pooled effect of seal materials', P),
]
EXTRA = doc('44', 'Longer follow-up', 'At one year the failure rates were similar.')


def make():
    h = Harness.__new__(Harness)
    h.cfg = cli.load_config(CONFIG)
    h.cfg.pop('rerank')
    h.cfg.pop('dense')
    h.pmc = None
    h.pubmed = Mock()
    h.pubmed.search.side_effect = lambda q, *_: [EXTRA] if q == 'Quartz longer follow-up' else REPORTS
    return h


class Fixture:
    def __init__(self, *, gap=None, edits=None, length=None, maximum=False):
        self.calls, self.gap, self.edits, self.length = {}, gap, edits or {}, length
        self.maximum = maximum

    def __call__(self, tag, raw):
        if tag in self.calls:
            raise AssertionError('repeated call')
        req = json.loads(raw)
        self.calls[tag] = req
        data = json.loads(req['messages'][1]['content'])
        schema = req['response_format']['json_schema']['schema']
        Draft202012Validator.check_schema(schema)
        if tag == 'plan':
            value = dict(facets=['failure by arm', 'pooled effect'], queries=['seal Quartz'], min_year=None)
        elif tag == 'screen':
            value = dict(reports=['D1', 'D2', 'D3'])
        elif tag in ('read', 'supplement'):
            def atom(r, text, ctx=(), facet='F1'):
                return dict(facet=facet, outcome='failure', comparison='Quartz vs Copper',
                            result=[r], context=list(ctx), text=text)
            if tag == 'read':
                value = dict(observations=[atom('S2', A, ['S1']), atom('S3', B), atom('S4', P, facet='F2')],
                             search=[self.gap] if self.gap else [])
            else:
                value = dict(observations=[atom('S5', EXTRA['abstract'])])
        elif tag == 'write':
            value = dict(sentences=[dict(uses=['U1', 'U2'], text='The studies reported different failure rates.'),
                                    dict(uses=['U3'], text=P)])
            if 'supplement' in self.calls and len(data['observations']) == 4:
                value['sentences'].append(dict(uses=['U4'], text=EXTRA['abstract']))
        elif tag == 'local':
            value = {c['id']:'ok' for c in data['cases']}
        else:
            value = dict(reject=[], residual_safe=True, defect='')
        if tag in self.edits:
            value = self.edits[tag](value)
        return dict(prompt=340, completion=req['max_tokens'] if self.maximum or self.length == tag else 32,
                    finish='length' if self.length == tag else 'stop', value=value)

    def packet(self, tag):
        return json.loads(self.calls[tag]['messages'][1]['content'])


def gap(kind='missing'):
    return dict(kind=kind, facet='F1', need='Longer follow-up', query='Quartz longer follow-up')


def veto(*keys):
    return lambda v: {k:'wrong' if k in keys else x for k, x in v.items()}


class FastTests(unittest.TestCase):
    def run_fast(self, fixture, h=None):
        h = h or make()
        s=h.run('fiction', Q, fast_backend=fixture)
        self.assertEqual(len(fixture.calls), s.events[-1]['attempts'])
        return s

    def test_six_calls_static_and_real_render(self):
        b=Fixture(maximum=True)
        s=self.run_fast(b)
        self.assertEqual(list(b.calls), ['plan', 'screen', 'read', 'write', 'local', 'whole'])
        self.assertEqual(s.cost()['completion_tokens'], 2944)
        self.assertEqual(s.events[-1]['reserved'], 2944)
        self.assertEqual(s.events[-1]['peak_context_reserved'], 1428)
        self.assertTrue(all(r['model'] == fast.p.QWEN and not r['chat_template_kwargs']['enable_thinking']
                            for r in b.calls.values()))
        row=export.render(s, 'team', 'entry')
        self.assertEqual(export.verbatim_issues(s), [])
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2'])
        self.assertEqual(row['sentences'][1]['sentence2']['supported_citations'], ['3'])
        self.assertEqual(row['references'][0]['ref_excerpt'], A + ' ... Adults received Quartz or Copper.')
        self.assertEqual(row['references'][2]['ref_excerpt'], P)
        self.assertNotIn('U3', b.calls['local']['response_format']['json_schema']['schema']['properties'])
        self.assertEqual(s.events[-1]['status'], 'delivered')

    def test_single_expansion_and_new_exact_source(self):
        b=Fixture(gap=gap(), maximum=True)
        s=self.run_fast(b)
        self.assertEqual(list(b.calls), list(fast.CAP))
        self.assertEqual(s.cost()['completion_tokens'], 3584)
        self.assertEqual(s.events[-1]['reserved'], 3584)
        self.assertEqual(s.rounds[-1], dict(tag='SEARCH_EXPANDED', queries=['Quartz longer follow-up']))
        self.assertEqual(s.answer[-1]['spans'], ['44#a0'])
        self.assertEqual(s.answer[0]['spans'], ['11#a1', '11#a0', '22#a0'])
        self.assertNotIn('S1', b.packet('supplement')['reports'][0]['lines'])

    def test_conflict_requires_two_observations(self):
        b=Fixture(gap=gap('conflict'))
        self.assertEqual(len(self.run_fast(b).rounds), 2)
        b=Fixture(gap={**gap('conflict'), 'facet':'F2', 'query':'pooled longer follow-up'})
        s=self.run_fast(b)
        self.assertEqual(s.events[-1]['challenge'], 'missing_conflict_sides')
        self.assertNotIn('supplement', b.calls)

    def test_unlinked_or_duplicate_never_buys_search(self):
        for q in ('seal Quartz', 'distant fossils only'):
            b=Fixture(gap={**gap(), 'query':q})
            self.assertEqual(len(self.run_fast(b).rounds), 1)

    def test_rejected_synthesis_retains_only_individually_accepted_atoms(self):
        b=Fixture(edits={'local':veto('D1', 'U2')})
        s=self.run_fast(b)
        self.assertEqual(s.answer, [dict(text=A, spans=['11#a1', '11#a0']), dict(text=P, spans=['33#a0'])])
        packet=b.packet('whole')
        self.assertEqual([x['id'] for x in packet['answer']], ['U1', 'D2'])
        self.assertEqual(set(packet['sources']), {'S1', 'S2', 'S4'})
        self.assertNotIn(B, str(packet))
        self.assertEqual(s.events[-1]['recovered'], {'D1':['U1']})

    def test_static_number_failure_does_not_erase_core(self):
        def corrupt(v):
            v['sentences'][0]['text']='Failure improved by 999%.'
            return v
        b=Fixture(edits={'write':corrupt})
        s=self.run_fast(b)
        self.assertNotIn('999%', str(b.packet('local')))
        self.assertEqual([x['text'] for x in s.answer], [A, B, P])
        self.assertEqual([x['text'] for x in b.packet('whole')['answer']], [A, B, P])

    def test_one_report_cannot_import_other_context(self):
        def corrupt(v):
            v['observations'][0]['context']=['S3']
            return v
        b=Fixture(edits={'read':corrupt, 'write':lambda v:dict(sentences=[dict(uses=['U1'], text=B)])})
        s=self.run_fast(b)
        self.assertEqual(s.answer, [dict(text=B, spans=['22#a0'])])
        self.assertNotIn('S2', b.packet('write')['sources'])
        self.assertEqual(next(x for x in s.events if x['stage'] == 'fast_bind')['dropped'], [[1, 'mixed_or_repeated']])

    def test_semantic_rejection_and_no_duplicate_vote(self):
        b=Fixture(edits={'local':veto('D1', 'D2', 'U1', 'U2')})
        s=self.run_fast(b)
        self.assertFalse(s.answer)
        self.assertNotIn('whole', b.calls)
        self.assertEqual(s.events[-1]['status'], 'local_empty')

    def test_no_vote_repair_or_unaudited_whole(self):
        for bad in [lambda v:dict(ok=True), lambda v:{k:x for k, x in v.items() if k != 'D1'}]:
            b=Fixture(edits={'local':bad})
            s=self.run_fast(b)
            self.assertFalse(s.answer)
            self.assertNotIn('whole', b.calls)
            self.assertEqual(s.events[-1]['incomplete'], ['local'])
        for change in [dict(reject=[7]), dict(reject=[1, 1]), dict(residual_safe=False)]:
            s=self.run_fast(Fixture(edits={'whole':lambda v:{**v, **change}}))
            self.assertEqual(s.events[-1]['status'], 'unsafe_residual')
            self.assertFalse(s.answer)

    def test_whole_cannot_restore_rejected_combination(self):
        b=Fixture(edits={'whole':lambda v:{**v, 'reject':[1]}})
        s=self.run_fast(b)
        self.assertEqual([x['text'] for x in s.answer], [P])
        self.assertEqual(s.events[-1]['whole_rejected'], ['D1'])

    def test_length_usage_charged_no_retry(self):
        for stage in ['screen', 'read', 'local', 'whole']:
            b=Fixture(length=stage, maximum=True)
            s=self.run_fast(b)
            self.assertFalse(s.answer)
            self.assertEqual(s.events[-1]['incomplete'], [stage])
            self.assertEqual(s.events[-1]['reserved'], s.cost()['completion_tokens'])
        b=Fixture(length='write')
        s=self.run_fast(b)
        self.assertEqual([a['text'] for a in s.answer], [A, B, P])
        self.assertEqual(s.events[-1]['incomplete'], ['write'])
        self.assertEqual(list(b.calls)[-2:], ['local', 'whole'])

    def test_switch_only_admission(self):
        c, g=Fixture(), Fixture()
        h=make()
        self.run_fast(c, h)
        h.cfg['fast']['admission']='gpt'
        self.run_fast(g, h)
        for k in c.calls:
            if k in ('whole', 'local'):
                self.assertEqual(c.calls[k]['messages'], g.calls[k]['messages'])
                self.assertEqual(c.calls[k]['response_format'], g.calls[k]['response_format'])
                self.assertEqual(g.calls[k]['reasoning_effort'], 'low')
                self.assertEqual(g.calls[k]['model'], fast.p.GPT)
                self.assertEqual(c.calls[k]['max_tokens'], g.calls[k]['max_tokens'])
            else:
                self.assertEqual(c.calls[k], g.calls[k])

    def test_ambiguous_send_stops_without_retry(self):
        h=make()
        with patch.object(fast.full_writer, '_local', side_effect=TimeoutError) as post:
            s=h.run('fiction', Q)
        self.assertEqual(post.call_count, 1)
        self.assertEqual(s.events[-1]['attempts'], 1)
        self.assertEqual(s.events[-1]['usage_unknown'], 1)
        self.assertEqual(s.events[-1]['reserved'], fast.CAP['plan'])
        self.assertFalse(s.answer)

    def test_malformed_and_over_cap(self):
        for patch_result in (dict(prompt=True), dict(completion=289), dict(prompt=32760)):
            h=make()
            with patch.object(fast.full_writer, '_local', return_value=dict(
                    dict(prompt=10, completion=10, finish='stop', value={}), **patch_result)):
                s=h.run('fiction', Q)
            self.assertFalse(s.answer)
            self.assertEqual(s.events[-1]['attempts'], 1)
            self.assertNotEqual(s.events[-1]['status'], 'delivered')

    def test_no_context_cut(self):
        b=Fixture()
        s=make().run('fiction', 'oversize '*5000, fast_backend=b)
        self.assertEqual(s.events[-1]['status'], 'plan_context_bound')
        self.assertFalse(b.calls)

    def test_off_does_not_call_fast(self):
        h=make()
        h.cfg.pop('fast')
        stub=State('a', 'b')
        h.initial=Mock(return_value=(stub, False))
        h.finish_initial=Mock(return_value=stub)
        with patch.object(fast, 'run', side_effect=AssertionError):
            self.assertIs(h.run('a', 'b'), stub)
            h.cfg['fast']={'enabled':False}
            self.assertIs(h.run('a', 'b'), stub)

    def test_reject_foreign_control(self):
        h=make()
        for kw in [dict(plan={}), dict(shared_write=object())]:
            with self.assertRaises(ValueError): h.run('fiction', Q, **kw)
        h.cfg['full_writer']={'enabled':True}
        with self.assertRaises(ValueError): h.run('fiction', Q)

    def test_shared_harness_concurrency(self):
        h=make()
        def run_one(i):
            f=Fixture(gap=gap() if i%2 else None)
            return h.run(str(i), Q, fast_backend=f)
        with ThreadPoolExecutor(max_workers=4) as ex:
            states=list(ex.map(run_one, range(8)))
        self.assertEqual([s.qid for s in states], list(map(str, range(8))))
        self.assertEqual([s.events[-1]['attempts'] for s in states], [6, 7]*4)
        self.assertEqual([len(s.answer) for s in states], [2, 3]*4)


class WindowTests(unittest.TestCase):
    def test_recover_deep_identity_without_positive_result_verb(self):
        h=make()
        s=State('fixture', 'Compare the TOPAZ study and CEDAR cohorts.', rounds=[{}])
        for j in range(110):
            d=h._doc(doc(str(j), 'Cohort comparison', 'Other relevant measurements.'))
            d['rounds']={'0':1/(1 + j)}
            if j == 101:
                d.update(title='Cohort comparison', authors=['CEDAR Investigators'],
                         abstract='No consistent difference was evident.')
            s.docs[str(j)]=d
        before=deepcopy(s.docs)
        keys, ranks=evidence.frontier(s, ['cohort comparison'])
        self.assertEqual(s.docs, before)
        self.assertEqual(ranks['101'], 102)
        menu, links=evidence.menu(s, keys)
        self.assertIn('101', links.values())
        self.assertTrue({str(k) for k in range(30)} <= set(links.values()))
        reports, visible, _=evidence.window(h, s, ['101'], [], {})
        self.assertEqual(visible, {'S1':'101#a0'})
        self.assertNotIn('CEDAR', str(reports))
        self.assertIn('No consistent difference', str(reports))

    def test_context_and_pmc_window(self):
        h=make()
        s=State('x', Q)
        d=h._doc(REPORTS[0])
        d['pmcid']='PMC11'
        d['passages']={'PMC11:9':dict(text='No evidence for a pooled advantage.', section='Results')}
        s.docs[d['key']]=d
        a={}
        reports, vis, _=evidence.window(h, s, ['11'], [], a)
        self.assertEqual(vis['S3'], 'PMC11:9.s0')
        self.assertEqual(list(vis), list(reports[0]['lines']))
        self.assertFalse(evidence.window(h, s, ['11'], [], a, supplement=True)[0])
        d['passages']['PMC11:9']['text']='Unrelated new text.'
        d['passages']['PMC11:10']=dict(text='Another new line.', section='Discussion')
        with self.assertRaisesRegex(ValueError, 'source drift'):
            evidence.window(h, s, ['11'], [], a, supplement=True)

    def test_foreign_pmc_not_exported(self):
        h=make()
        s=State('x', Q)
        d=h._doc(REPORTS[0])
        d['pmcid']='PMC11'
        d['passages']={'PMC22:9':dict(text='A false link.', section='Results')}
        s.docs['11']=d
        with self.assertRaisesRegex(ValueError, 'foreign passage'):
            evidence.window(h, s, ['11'], [], {})

    def test_mixed_semantic_limits(self):
        # A wrongly affirmative Local AND Whole still permit a semantic overclaim.
        def change(v):
            v['sentences'][0]['text']='The first material drove the pooled difference.'
            return v
        s=make().run('x', Q, fast_backend=Fixture(edits={'write':change}))
        self.assertIn('drove', s.answer[0]['text'])
        s=make().run('x', Q, fast_backend=Fixture(edits={'write':change, 'local':veto('D1')}))
        self.assertEqual([x['text'] for x in s.answer], [A, B, P])


class CliTest(unittest.TestCase):
    def test_real_cli_export_with_only_models_and_index_mocked(self):
        import sys
        from contextlib import redirect_stdout
        from io import StringIO
        with tempfile.TemporaryDirectory(dir='.') as folder:
            root=Path(folder).resolve()
            cfg=root/'synthetic.toml'
            cfg.write_text(f'extends = "{CONFIG}"\n[paths]\npubmed_index="{root}/fake"\npmc_index="{root}/nopmc"\n')
            inp=root/'input.jsonl'
            inp.write_text(json.dumps(dict(info_need_id='fixture', info_need=Q)) + '\n')
            for ok in (True, False):
                out=root/str(ok)
                args=['medharness', 'run', '--config', str(cfg), '--questions', str(inp), '--out', str(out)]
                fixture=Fixture(length=None if ok else 'whole')
                tags=iter(['plan', 'screen', 'read', 'write', 'local', 'whole'])
                def fake(cfg, role, raw):
                    self.assertEqual(role, 'write')
                    return fixture(next(tags), raw)
                # Use actual Harness.__init__, .run, .retrieve and ._rank_articles.
                with patch.object(sys, 'argv', args), patch('medharness.pipeline.index.pubmed', return_value=make().pubmed), \
                    patch('medharness.rerank.CrossEncoder') as rerank, patch('medharness.dense.DenseIndex'), \
                    patch.object(fast.full_writer, '_local', side_effect=fake), redirect_stdout(StringIO()):
                    rerank.return_value.score.side_effect=lambda q, texts:list(range(len(texts), 0, -1))
                    cli.main()
                answer=json.loads((out/'answers.jsonl').read_text())
                manifest=json.loads((out/'manifest.json').read_text())
                trace=json.loads((out/'traces/fixture.json').read_text())
                self.assertEqual(bool(answer['sentences']), ok)
                self.assertEqual(manifest['errors'], int(not ok))
                self.assertEqual(manifest['fast']['empty'], int(not ok))
                self.assertEqual(trace['cost']['llm_calls'], 6)
                self.assertEqual(trace['verbatim_issues'], [])
                self.assertEqual(trace['events'][-1]['reserved'], 2944)
                if ok:
                    self.assertEqual(len(answer['references']), 3)
                else:
                    self.assertEqual(json.loads((out/'errors.jsonl').read_text())['error'], 'invalid_whole')


if __name__ == '__main__':
    unittest.main()
