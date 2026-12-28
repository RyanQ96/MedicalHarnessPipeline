"""CPU-only scripted sources and model replies. Exercise actual request and export paths."""
import asyncio
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from spark2 import anchored, pipeline, run, throughput

FLAGS = dict(bound_throughput=True, outcome_relations=True, relation_context=True, anchored_synthesis=True)
QUESTION = 'Did ORBIT and SKY agree on noninferiority for response with parallel filtration?'
FIRST = 'In ORBIT, Norithan met the response noninferiority margin versus placebo (62% vs 61%).'
SECOND = 'In the coastal trial, Selithan did not establish response noninferiority versus placebo (52% vs 59%).'
CONTRAST = 'Parallel filtration met the response noninferiority margin in ORBIT but not in the coastal trial.'
UNSAFE = 'The two subgroups showed heterogeneous effects on response.'
IDS = ['P1.F1', 'P3.F1']


def vote(**issues):
    return dict(dict.fromkeys(throughput.AXES, 'pass'), **issues)


def packet(i):
    drug, location = ('Norithan', 'inland') if i == 1 else ('Selithan', 'coastal')
    result = ('Response was 62% vs 61%, meeting the noninferiority margin.' if i == 1 else
              'Response was 52% vs 59%, failing to establish noninferiority.')
    units = [('Methods', f'The {location} trial randomized adults to {drug} or placebo.'),
             ('Results', result),
             ('Discussion', f'Another trial assigned {drug} or placebo.'),
             ('Design', f'{drug} uses parallel filtration.')]
    if i == 1:
        units.append(('Registration', 'ORBIT ClinicalTrials.gov registration.'))
    if i == 2:
        units = [('Review', 'Our review summarizes ORBIT.')]
    return dict(key=str(i), pmid=str(i), pmcid='', title='Review' if i == 2 else 'Response trial',
                year=2020, journal='Test', authors=['Example A'], fulltext=False,
                pub_types=['Review' if i == 2 else 'Randomized Controlled Trial'],
                units=[dict(id=f'S{j}', src='abstract', section=s, text=t) for j, (s, t) in enumerate(units, 1)])


class Retrieval:
    def multi_search(self, queries, **kwargs):
        return [(str(i), 1, packet(i)) for i in ([3] if queries == ['coastal'] else [1, 2])]

    def packet(self, doc, *args, **kwargs):
        return doc

    def score(self, question, texts):
        return [1] * len(texts)


class Script:
    def __init__(self, fail=False):
        self.calls, self.ledger, self.fail = [], [], fail

    async def close(self):
        pass

    async def chat(self, messages, **kw):
        tag, body = kw['tag'], messages[1]['content']
        self.calls.append((tag, messages, kw))
        if tag == 'plan':
            return dict(question_type='named_trial_comparison', facets=[dict(need='Response by report vs placebo')],
                        entity_expansions=[], queries=['trial', 'response', 'placebo'])
        if tag == 'read':
            i = int(body.split('PMID: ')[1][0])
            study = dict(label=['ORBIT', 'Example review', 'SKY'][i-1], population='adults',
                         design='narrative review' if i == 2 else 'randomized controlled trial',
                         intervention_or_exposure='Norithan' if i == 1 else 'Selithan', comparator='placebo',
                         follow_up='')
            claim = [FIRST, 'The review describes ORBIT.', SECOND][i-1]
            return dict(study=study, findings=[dict(evidence=['S1' if i == 2 else 'S2'], claim=claim,
                                                      context=[], facets=['f1'])])
        if tag == 'map':
            more = 'P3.F1' not in body
            return dict(key_points=[dict(kind='finding', cards=[k], point='Response') for k in IDS[:1 if more else 2]],
                        conflicts=[], missing=['coastal trial'] if more else [], followup_queries=['coastal'] if more else [])
        if tag == 'write':
            return dict(sentences=[dict(text=FIRST, cards=IDS[:1]), dict(text=SECOND, cards=IDS[1:]),
                                   dict(text=UNSAFE, cards=IDS), dict(text='Review recap.', cards=['P2.F1'])])
        if tag == 'verify':
            if self.fail:
                raise RuntimeError('transport failure')
            return vote(scope='fail', strength='fail') if UNSAFE in body else vote()
        if tag == 'relation_propose':
            return dict(outcomes=[dict(cards=IDS, endpoint='response', aspect='noninferiority',
                                       comparison='uncertain', coverage='missing', text=CONTRAST)], replace=0)
        if tag in ('relation_local', 'relation_whole'):
            return dict.fromkeys(kw['schema']['required'], 'pass')
        raise AssertionError(tag)


class TestCandidate(unittest.TestCase):
    def test_requires_full_path_and_keeps_read_budget(self):
        for key in ('bound_throughput', 'outcome_relations', 'relation_context', 'label_check', 'verify', 'followup'):
            with self.assertRaises(ValueError):
                pipeline.Pipeline(None, None, None, dict(FLAGS, **{key: False}))
        fast = pipeline.Pipeline(None, None, None, dict(FLAGS, anchored_synthesis=False))
        self.assertIs(fast.instructions, throughput)
        pipe = pipeline.Pipeline(None, None, None, FLAGS)
        self.assertIs(pipe.fast, throughput)
        self.assertEqual((pipe.cfg['n_read'], pipe.cfg['n_read_followup']), (30, 8))
        self.assertNotIn('a trial name from the question only', anchored.READ_INSTRUCTION)
        self.assertIn('misspelled drug', anchored.CHECK_INSTRUCTION)
        self.assertIn('Independent populations', anchored.CHECK_INSTRUCTION)

    def test_real_followup_reject_compound_restore_relation_and_export(self):
        client = Script()
        pipe = pipeline.Pipeline(client, Retrieval(), Retrieval(), FLAGS)
        tr = asyncio.run(pipe.run('example', QUESTION))
        obj = pipeline.to_submission(tr)
        self.assertEqual([tag for tag, _, _ in client.calls],
                         ['plan', 'read', 'read', 'map', 'read', 'map', 'write', 'verify', 'verify', 'verify',
                          'relation_propose', 'relation_local', 'relation_whole'])
        self.assertEqual(tr['cards'][0]['context'], ['S5', 'S1'])
        self.assertEqual(tr['cards'][2]['study']['label'], 'Example 2020 RCT')
        self.assertEqual(tr['verify'][2]['verdict'], 'unsupported')
        self.assertEqual(tr['relation_audit']['state'], 'accept')
        self.assertEqual(tr['relation_audit']['context'], [{'1': 'S4', '3': 'S4'}])
        self.assertEqual([s['text'] for s in tr['final']], [FIRST, SECOND, CONTRAST])
        self.assertEqual(obj['sentences'][-1]['sentence3']['supported_citations'], ['1', '2'])
        for tag, msgs, kw in client.calls:
            body = msgs[1]['content']
            if tag == 'read':
                self.assertIs(kw['schema'], throughput.READ)
            if tag in ('map', 'write'):
                self.assertIn('randomized adults to Norithan or placebo', body)
                self.assertNotIn('Another trial assigned', body)
            if tag == 'map':
                self.assertIn('publication types: Review', body)
            if tag == 'write':
                self.assertNotIn('P2.F1', body)
                self.assertIn('Selithan or placebo', body)
            if tag.startswith('relation_'):
                self.assertNotIn(UNSAFE, body)
            if tag == 'relation_local':
                self.assertEqual([x['excerpt'] for x in json.loads(body)['evidence']],
                                 [r['ref_excerpt'] for r in obj['references']])
        self.assertIn('ORBIT ClinicalTrials', obj['references'][0]['ref_excerpt'])
        self.assertNotIn('SKY', obj['response_str'])
        self.assertNotIn('Review', obj['response_str'])

    def test_compare_request_rolls_back_unchecked_context(self):
        class Reject(Script):
            async def chat(self, messages, **kw):
                reply = await super().chat(messages, **kw)
                if kw['tag'] == 'relation_whole':
                    reply['inference'] = 'unclear'
                return reply

        q = 'Compare ORBIT and SKY on noninferiority for response with parallel filtration.'
        pipe = pipeline.Pipeline(Reject(), Retrieval(), Retrieval(), FLAGS)
        tr = asyncio.run(pipe.run('q', q))
        self.assertEqual(tr['relation_audit']['state'], 'reject_whole')
        self.assertEqual([s['text'] for s in tr['final']], [FIRST, SECOND])
        self.assertNotIn('parallel filtration', str(pipeline.to_submission(tr)['references']))

    def test_optional_scope_runs_only_after_relation_export(self):
        class Recap(Script):
            async def chat(self, messages, **kw):
                tag = kw['tag']
                if tag.startswith('scope_'):
                    self.calls.append((tag, messages, kw))
                    if tag == 'scope_propose':
                        return dict(action='remove', index=3, alternative=4, old='', new='', unit='')
                    return dict.fromkeys(kw['schema']['required'], 'pass')
                reply = await super().chat(messages, **kw)
                if tag == 'map':
                    reply['key_points'].append(dict(kind='finding', point='Recap', cards=['P2.F1']))
                return reply

        with self.assertRaises(ValueError):
            pipeline.Pipeline(None, None, None, dict(secondary_scope=True))
        client = Recap()
        pipe = pipeline.Pipeline(client, Retrieval(), Retrieval(), dict(FLAGS, secondary_scope=True))
        tr = asyncio.run(pipe.run('example', QUESTION))
        self.assertEqual([tag for tag, _, _ in client.calls[-4:]],
                         ['relation_whole', 'scope_propose', 'scope_local', 'scope_whole'])
        self.assertEqual(tr['scope_audit']['state'], 'accept')
        self.assertIn('secondary_scope', tr['timings'])
        obj = pipeline.to_submission(tr)
        self.assertEqual([s['text'] for s in tr['final']], [FIRST, SECOND, CONTRAST])
        self.assertNotIn('Review', obj['response_str'])

    def test_runner_persists_failure_without_reusing_trace(self):
        with TemporaryDirectory(dir='.') as tmp:
            out = Path(tmp)
            (out / 'traces').mkdir()
            trace = out / 'traces/example.json'
            trace.write_text('{"final":["STALE_ANSWER"]}')
            questions = out / 'input.jsonl'
            questions.write_text(json.dumps(dict(qid='example', question=QUESTION, answer='OLD_ANSWER')))
            args = SimpleNamespace(out=tmp, questions=[questions], qids='', concurrency=1, cfg=json.dumps(FLAGS),
                                   pubmed_index='', pmc_index='', reranker='', rerank_device='cpu', llm_url='',
                                   max_inflight=1, submission_id='test')
            client = Script(fail=True)
            with (patch('spark2.search.Retriever', return_value=Retrieval()),
                  patch('spark2.search.Reranker', return_value=Retrieval()),
                  patch('spark2.llm.LLM', return_value=client), patch('spark2.run._provenance', return_value={}),
                  redirect_stderr(StringIO()), redirect_stdout(StringIO())):
                asyncio.run(run.main_async(args))
            failed = json.loads(trace.read_text())
            self.assertIn('no independently supported', failed['failure'])
            self.assertEqual(len(failed['packets']), 3)
            self.assertEqual([v['verdict'] for v in failed['verify']], ['error'] * 3)
            self.assertEqual(failed['final'], [])
            self.assertEqual((out / 'answers.jsonl').read_text(), '')
            self.assertNotIn('_ANSWER', str(client.calls))
            self.assertNotIn('_ANSWER', str(failed))
            with self.assertRaises(ValueError):
                pipeline.to_submission(failed)

    def test_separate_arm_lines_stay_with_finding_and_display_once(self):
        pk = packet(1)
        pk['units'][0]['text'] = 'Inland adults in the active arm received Norithan.'
        pk['units'].append(dict(id='S6', text='The reference arm received placebo.', section='Methods'))
        pipe = pipeline.Pipeline(Script(), None, None, FLAGS)
        _, cards = asyncio.run(pipe.read('q', QUESTION, dict(facets=[]), pk, 1))
        card, = cards
        self.assertEqual(set(card['context']), {'S1', 'S5', 'S6'})
        view = pipeline._cards_by_paper([card, dict(card, id='P1.F2')])
        self.assertEqual(view.count('reference arm received placebo'), 1)
        self.assertIn('source S6 for P1.F1, P1.F2', view)
        self.assertNotIn('Another trial', view)

    def test_preserve_same_text_with_valid_source_and_unique_review_result(self):
        class WithReview(Script):
            async def chat(self, messages, **kw):
                if kw['tag'] == 'map':
                    return dict(key_points=[dict(kind='finding', point='Response', cards=['P1.F1', 'P2.F1'])],
                                missing=[], conflicts=[])
                if kw['tag'] == 'write':
                    return dict(sentences=[dict(text=FIRST, cards=['P2.F1']), dict(text=FIRST, cards=['P1.F1']),
                                           dict(text='The review summarizes ORBIT.', cards=['P2.F1']),
                                           dict(text='ORBIT was summarized by the review.', cards=['P2.F1'])])
                if kw['tag'] == 'verify' and FIRST in messages[1]['content'] and 'Paper: Review' in messages[1]['content']:
                    return vote(identity='fail', numbers='fail')
                return await super().chat(messages, **kw)

        pipe = pipeline.Pipeline(WithReview(), Retrieval(), Retrieval(), FLAGS)
        tr = asyncio.run(pipe.run('q', 'What did the trial and the review report?'))
        self.assertEqual([s['text'] for s in tr['final']], [FIRST, 'The review summarizes ORBIT.'])
        self.assertEqual(tr['final'][0]['cards'], ['P1.F1'])


class TestLocalEdits(unittest.TestCase):
    def check(self, text, *steps, ids=('P1.F1',)):
        calls = []
        responses = iter(steps)

        async def chat(messages, **kw):
            calls.append((kw['tag'], messages[1]['content']))
            return next(responses)

        context = {'1': ['S1', 'S4', 'S5'], '2': [], '3': ['S1', 'S4']}
        cards = {cid: dict(paper_key=cid[1], study=dict(label=''), evidence=['S1' if cid[1] == '2' else 'S2'],
                           context=context[cid[1]])
                 for cid in ids}
        packets = {cid[1]: packet(int(cid[1])) for cid in ids}
        records, final = asyncio.run(throughput.verify_batch(
            SimpleNamespace(chat=chat), 'q', {}, [dict(text=text, cards=list(ids))], cards, packets,
            policy=anchored))
        self.assertEqual(records[0]['axes'], steps[0])
        self.assertNotEqual(records[0]['verdict'], 'error')
        self.calls = calls
        return [s['text'] for s in final]

    def test_spelling_and_grounded_descriptor_require_clean_independent_check(self):
        for axis, old, new in [('scope', 'Norihthan', 'Norithan'), ('identity', 'SKY', 'the inland trial'),
                               ('arms', 'versus control', 'versus placebo')]:
            good = FIRST.replace('ORBIT', 'the inland trial')
            bad = good.replace(new, old)
            for recheck, expected in [(vote(), [good]), (vote(scope='unclear'), [])]:
                with self.subTest(axis=axis, expected=expected):
                    self.assertEqual(self.check(bad, vote(**{axis: 'fail'}), dict(old=old, new=new), recheck), expected)
                    self.assertEqual([tag for tag, _ in self.calls], ['verify', 'repair', 'verify'])
                    self.assertNotIn(old, self.calls[-1][1])
                    self.assertNotIn('Issues:', self.calls[-1][1])
                    self.assertIn('inland trial randomized', self.calls[-1][1])

    def test_swapped_arms_values_wrong_role_and_broad_rewrites(self):
        swapped = 'Placebo met noninferiority versus Norithan (61% vs 62%).'
        self.assertEqual(self.check(swapped, vote(arms='fail'), dict(old='61% vs 62%', new='62% vs 61%')), [])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.check(swapped, vote(arms='fail', strength='fail')), [])
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.check('This primary trial reported response.', vote(identity='fail'),
                                    dict(old='primary trial', new='ORBIT trial'), ids=['P2.F1']), [])
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.check(FIRST, vote(identity='fail'), dict(old=FIRST, new=SECOND)), [])
        self.assertEqual(len(self.calls), 2)

    def test_no_compound_rewrite_even_for_one_objection(self):
        for axis in ('scope', 'strength', 'identity'):
            self.assertEqual(self.check(UNSAFE, vote(**{axis: 'fail'}), ids=IDS), [])
            self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.check(CONTRAST, vote(), ids=IDS), [CONTRAST])
