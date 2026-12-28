"""Fictional CPU-only reports; exercise real stage boundaries, not model quality."""
import asyncio
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from spark2 import analysis_roles as roles, anchored, pipeline, run, throughput


Q5 = dict(bound_throughput=True, outcome_relations=True, relation_context=True, anchored_synthesis=True,
          secondary_scope=True, subset_witness=True, scope_binding=True, scope_bridge=True)
T5 = dict(Q5, analysis_roles=True)
QUESTION = 'What were all the beacon delays and the pooled result for the relay versus the cable?'
ENROLL = 'The network enrolled all beacons, including hill stations, assigning relay, fiber or cable.'
METHOD = 'In the hill subset, we analyzed transmission delay at dawn by assigned link.'
OTHER = 'We assessed transmission delay for all assigned stations at noon.'
ESTIMATE = 'At dawn delay was lower with relay (42 ms) and fiber (45 ms) than cable (56 ms).'
LIMITS = 'For relay versus cable the difference was -14 ms (95% CI -18 to -10 ms).'
NOON = 'At noon, delay was 31 ms on relay, 32 ms on fiber and 34 ms on cable.'
RECAP = 'The review restates the network report of lower dawn delay on relay than cable.'
POOL = 'Pooling the independent networks gave a delay difference of -9 ms for relay versus cable.'
DAWN = ('Among hill stations at dawn, delay was lower on relay (42 ms) and fiber (45 ms) than cable '
        '(56 ms); relay versus cable difference -14 ms (95% CI -18 to -10 ms).')
ALL = 'Among all assigned stations at noon, delay was 31 ms on relay, 32 ms on fiber and 34 ms on cable.'
POOLED = 'The review pooled independent networks and found -9 ms for relay versus cable delay.'
KEEP = dict(action='keep', index=0, alternative=0, old='', new='', unit='')


def packet(key, title, lines, types=()):
    return dict(key=key, pmid=key, pmcid='', title=title, year=2024, authors=['Example J'], journal='Fiction',
                fulltext=False, pub_types=list(types), units=[
                    dict(id=f'S{i}', section=sec, text=text, src='abstract')
                    for i, (sec, text) in enumerate(lines, 1)])


def finding(claim, evidence, method='', enrollment='', attribution='', context=()):
    return dict(evidence=evidence, method=method, enrollment=enrollment, attribution=attribution,
                context=list(context), claim=claim, facets=['f1'])


def report(findings, review=False):
    study = dict(label='Example review' if review else 'Network report', population='reader population guess',
                 design='systematic review' if review else 'cohort', intervention_or_exposure='relay and fiber',
                 comparator='cable', follow_up='')
    return dict(study=study, findings=findings)


def network():
    original = packet('101', 'Beacon network', [
        ('Methods', ENROLL), ('Methods', METHOD), ('Methods', OTHER), ('Results', ESTIMATE),
        ('Results', LIMITS), ('Results', NOON), ('Discussion', 'Unrelated weather station.')])
    review = packet('202', 'Network review', [
        ('Prior work', RECAP), ('Methods', 'We pooled trials of relay versus cable in independent networks.'),
        ('Results', POOL)], ['Systematic Review', 'Meta-Analysis'])
    return [original, review], {
        '101': report([finding(DAWN, ['S4', 'S5'], 'S2', 'S1', 'S4'), finding(ALL, ['S6'], 'S3', 'S1')]),
        '202': report([finding(RECAP, ['S1'], attribution='S1'), finding(POOLED, ['S3'], 'S2', '', 'S3')], True)}


def row(text, *ids):
    return dict(text=text, cards=list(ids))


class Local:
    """No models or indexes. Record the actual requests, supply controlled replies."""
    def __init__(self, fixture=None, sentences=None):
        self.papers, self.replies = fixture or network()
        self.sentences = sentences or [row(DAWN, 'P1.F1'), row(ALL, 'P1.F2'), row(POOLED, 'P2.F2')]
        self.calls, self.ledger = [], []

    def multi_search(self, queries, **kw):
        docs = self.papers[1:] if queries == ['pool'] else self.papers[:1]
        return [(doc['key'], 1, deepcopy(doc)) for doc in docs]

    def packet(self, doc, *args, **kw):
        return doc

    def score(self, question, texts):
        return [1] * len(texts)

    async def close(self):
        pass

    def requests(self, tag):
        return [(system, body, kwargs) for name, system, body, kwargs in self.calls if name == tag]

    async def chat(self, messages, **kw):
        tag, system, body = kw['tag'], messages[0]['content'], messages[1]['content']
        self.calls.append((tag, system, body, kw))
        if tag == 'plan':
            return dict(question_type='other', facets=[dict(id='f1', need='Link delay by analysis and time')],
                        queries=['delay', 'relay', 'cable'], year_min=None, year_max=None, entity_expansions=[])
        if tag == 'read':
            key = body.split('PMID: ')[1].split()[0]
            reply = deepcopy(self.replies[key])
            fields = kw['schema']['properties']['findings']['items']['properties']
            reply['findings'] = [{k: v for k, v in f.items() if k in fields} for f in reply['findings']]
            return reply
        if tag == 'map':
            more = len(self.papers) > 1 and 'P2.F2' not in body
            return dict(key_points=[dict(kind='finding', point='Delay by link', cards=s['cards'])
                                    for s in self.sentences if not more or 'P2.F2' not in s['cards']],
                        conflicts=[], missing=['pooled result'] if more else [], followup_queries=['pool'] if more else [])
        if tag == 'write':
            return dict(sentences=deepcopy(self.sentences))
        if tag == 'scope_propose':
            return KEEP.copy()
        if tag == 'relation_propose':
            return dict(outcomes=[dict(endpoint='delay', aspect='direction', comparison='uncertain',
                                       coverage='insufficient', cards=['P1.F1', 'P2.F2'], text='')], replace=0)
        if tag == 'verify':
            return dict.fromkeys(throughput.AXES, 'pass')
        raise AssertionError(tag)


def execute(client, flags=T5, question=QUESTION):
    return asyncio.run(pipeline.Pipeline(client, client, client, flags).run('fiction', question))


class TestFullCandidate(unittest.TestCase):
    def test_full_flags_required_off_and_on_calls(self):
        for key in [*Q5, 'anchors', 'verify', 'followup', 'identity_guard', 'label_check']:
            with self.subTest(key=key), self.assertRaises(ValueError):
                pipeline.Pipeline(None, None, None, dict(T5, **{key: False}))
        pipe = pipeline.Pipeline(None, None, None, T5)
        self.assertEqual((pipe.cfg['n_read'], pipe.cfg['n_read_followup'], pipe.cfg['max_read_tokens']), (30, 8, 3000))
        off, explicit, on = Local(), Local(), Local()
        old = execute(off, Q5)
        again = execute(explicit, dict(Q5, analysis_roles=False))
        new = execute(on)
        self.assertEqual(off.calls, explicit.calls)
        self.assertEqual(old['cards'], again['cards'])
        self.assertTrue(all('analysis_roles' not in c and 'role_sources' not in c for c in old['cards']))
        self.assertEqual(off.requests('read')[0][2]['schema'], throughput.READ)
        self.assertEqual(off.requests('verify')[0][0], anchored.CHECK_INSTRUCTION)
        self.assertEqual([c[0] for c in on.calls], ['plan', 'read', 'map', 'read', 'map', 'write',
                                                   'verify', 'verify', 'verify', 'scope_propose'])
        # No new requests, tags, seeds, budgets, or changes to unrelated schemas.
        for (tag, prior, _, kw), (stage, now, _, args) in zip(off.calls, on.calls, strict=True):
            self.assertEqual(stage, tag)
            self.assertEqual(args, dict(kw, schema=roles.READ) if tag == 'read' else kw)
            if tag in ('plan', 'read', 'map', 'write', 'verify'):
                self.assertNotEqual(' '.join(prior.split()), ' '.join(now.split()))
        self.assertIn('estimand actually asked for', on.requests('plan')[0][0])
        self.assertIn('who was ANALYZED', on.requests('read')[0][0])
        for tag in ('map', 'write'):
            self.assertIn('majority of reports', on.requests(tag)[0][0])
            self.assertIn('pooled result', on.requests(tag)[0][0])
        self.assertIn('material omitted restriction', on.requests('verify')[0][0])
        schema = roles.READ['properties']['findings']['items']
        self.assertEqual(set(schema['required']), {'evidence', 'method', 'enrollment', 'attribution',
                                                  'claim', 'context', 'facets'})
        self.assertNotIn('method', throughput.READ['properties']['findings']['items']['properties'])
        self.assertEqual(new['scope_audit']['state'], 'keep')

    def test_multi_analysis_followup_and_review_per_finding(self):
        client = Local()
        tr = execute(client)
        final_map, writer = client.requests('map')[-1][1], client.requests('write')[0][1]
        for body in (final_map, writer):
            self.assertIn('estimate=S4,S5 method=S2 enrollment=S1 attribution=S4', body)
            self.assertIn('estimate=S6 method=S3 enrollment=S1 attribution=-', body)
            self.assertIn('estimate=S3 method=S2 enrollment=- attribution=S3', body)
            self.assertEqual(body.count(ENROLL), 1)
            for source in (METHOD, OTHER, ESTIMATE, LIMITS, NOON, POOL):
                self.assertIn(source, body)
            self.assertNotIn('reader population guess', body)
            self.assertNotIn('Unrelated weather', body)
        self.assertIn('estimate=S1 method=- enrollment=- attribution=S1', final_map)
        self.assertIn(RECAP, final_map)
        self.assertNotIn(RECAP, writer)
        self.assertNotIn('P2.F1', writer)
        self.assertEqual(tr['cards'][0]['analysis_roles']['estimate'], ['S4', 'S5'])
        first, second, pooled = [body for _, body, _ in client.requests('verify')]
        for text, include, exclude in [(first, [ENROLL, METHOD, ESTIMATE, LIMITS], [OTHER, NOON, POOL]),
                                       (second, [ENROLL, OTHER, NOON], [METHOD, ESTIMATE, POOL]),
                                       (pooled, [POOL, 'Publication types: Systematic Review'], [ENROLL, RECAP])]:
            self.assertIn('[Methods]', text)
            self.assertIn('[Results]', text)
            for phrase in include:
                self.assertIn(phrase, text)
            for phrase in [*exclude, 'method=', 'reader population guess', 'identity hint', 'P1.F']:
                self.assertNotIn(phrase, text)
        export = pipeline.to_submission(tr)
        self.assertEqual([s['text'] for s in tr['final']], [DAWN, ALL, POOLED])
        self.assertEqual([next(iter(s.values()))['supported_citations'] for s in export['sentences']],
                         [['1'], ['1'], ['2']])
        self.assertNotIn(RECAP, str(export))
        self.assertEqual(export['references'][0]['ref_excerpt'], ' ... '.join(
            ['Beacon network', ENROLL, METHOD, OTHER, ESTIMATE, LIMITS, NOON]))

    def test_runner_config_and_relation_then_scope(self):
        client = Local()
        with TemporaryDirectory(dir='.') as folder:
            out = Path(folder)
            inputs = [('fiction', 'Do the networks agree on delay?')]
            args = SimpleNamespace(out=folder, questions=[], qids='', concurrency=1, cfg=json.dumps(T5),
                                   pubmed_index='', pmc_index='', reranker='', rerank_device='cpu', llm_url='',
                                   max_inflight=1, submission_id='fiction')
            with (patch('spark2.run.load_questions', return_value=inputs),
                  patch('spark2.search.Retriever', return_value=client),
                  patch('spark2.search.Reranker', return_value=client), patch('spark2.llm.LLM', return_value=client),
                  patch('spark2.run._provenance', return_value={}), redirect_stdout(StringIO())):
                asyncio.run(run.main_async(args))
            summary = json.loads((out / 'summary.json').read_text())
            tr = json.loads((out / 'traces/fiction.json').read_text())
            self.assertEqual(summary['failures'], {})
            self.assertEqual(summary['cfg'], tr['cfg'])
            self.assertTrue(T5.items() <= tr['cfg'].items())
            self.assertIn(POOL, (out / 'answers.jsonl').read_text())
            self.assertEqual([c[0] for c in client.calls[-2:]], ['relation_propose', 'scope_propose'])
            self.assertIn('majority of reports', client.requests('relation_propose')[0][0])
            self.assertEqual((tr['relation_audit']['state'], tr['scope_audit']['state']), ('keep', 'keep'))

    def test_existing_scope_binding_can_correct_a_missed_restriction_or_roll_back(self):
        # Simulate an omission that slipped past the first scope vote. The Q5
        # safety net must still see enrollment, method, result and optional bridge.
        draft = 'Within the network, relay reduced transmission delay versus cable at dawn.'
        bridge = 'For hill stations, relay reduced transmission delay at dawn.'

        class SafetyNet(Local):
            async def chat(self, messages, **kw):
                tag = kw['tag']
                if tag not in ('scope_local', 'scope_whole'):
                    return await super().chat(messages, **kw)
                self.calls.append((tag, messages[0]['content'], messages[1]['content'], kw))
                vote = dict.fromkeys(kw['schema']['required'], 'pass')
                if tag == 'scope_local':
                    vote.update(enrollment='1:S1', method='1:S2', result='1:S4',
                                estimate_population='parent' if self.reject == tag else 'named_subset',
                                original_wording='omitted_restriction')
                elif self.reject == tag:
                    vote['preservation'] = 'unclear'
                return vote

        for reject, state in [(None, 'accept'), ('scope_local', 'reject_local'), ('scope_whole', 'reject_whole')]:
            with self.subTest(state=state):
                papers, replies = network()
                papers[0]['units'].append(dict(id='S8', section='Conclusions', text=bridge))
                client = SafetyNet((papers[:1], replies), [row(draft, 'P1.F1')])
                client.reject = reject
                tr = execute(client)
                self.assertEqual(tr['scope_audit']['state'], state, tr['scope_audit'])
                local = json.loads(client.requests('scope_local')[0][1])
                self.assertEqual(local['report']['units'], {
                    '1:S1': ENROLL, '1:S2': METHOD, '1:S4': ESTIMATE, '1:S5': LIMITS, '1:S8': bridge})
                self.assertEqual(local['report_sections']['1:S1'], 'Methods')
                self.assertNotIn(OTHER, client.requests('write')[0][1])
                self.assertNotIn(bridge, client.requests('verify')[0][1])
                self.assertEqual(bool(client.requests('scope_whole')), reject != 'scope_local')
                export = pipeline.to_submission(tr)
                self.assertEqual(bridge in export['references'][0]['ref_excerpt'], not reject)
                self.assertEqual(tr['final'][0]['text'], draft if reject else draft.replace(
                    'network,', 'network (hill subset),'))

    def test_identical_review_first_and_unique_pooled_elaboration(self):
        duplicate = 'Dawn delay was lower with relay than cable.'
        client = Local(sentences=[row(duplicate, 'P2.F1'), row(duplicate, 'P1.F1'), row(POOLED, 'P2.F2'),
                                  row('The pooling included independent networks.', 'P2.F2')])
        # Even if the verifier accepted both identical statements, citation
        # preference must not erase distinct science on a previously used card.
        tr = execute(client)
        self.assertEqual([v['verdict'] for v in tr['verify']], ['supported'] * 4)
        self.assertEqual([x['cards'] for x in tr['final']], [['P1.F1'], ['P2.F2'], ['P2.F2']])
        self.assertEqual(tr['final'][-1]['text'], client.sentences[-1]['text'])


class TestSourceBoundaries(unittest.TestCase):
    def single(self, lines, f, text=None):
        pk = packet('303', 'Fabric tests', lines)
        return Local(([pk], {'303': report([f])}), [row(text or f['claim'], 'P1.F1')])

    def test_combined_absent_bad_pointer_not_a_veto_or_a_new_source(self):
        observation = 'Among blue swatches, satin retained 76% of its color.'
        for method in ('S1', '', None, 'P2.S1', 'S99', 'not source text'):
            with self.subTest(method=method):
                client = self.single([('Body', observation), ('Methods', 'We also studied cotton.')],
                                     finding(observation, ['S1'], method, '', 'S1'))
                tr = execute(client)
                card, = tr['cards']
                self.assertEqual(card['analysis_roles']['method'], 'S1' if method == 'S1' else '')
                self.assertEqual(card['context'], [])
                self.assertEqual(tr['final'][0]['text'], observation)
                self.assertEqual(client.requests('verify')[0][1].count(observation), 2)
                self.assertNotIn('cotton', str(pipeline.to_submission(tr)))
                self.assertNotIn('not source text', client.requests('map')[0][1])

    def test_same_time_endpoint_and_values_do_not_merge_two_analysis_sets(self):
        # Same headline, time, values and units, but reversed arms and distinct
        # samples. Source selection must not rely on number or vocabulary overlap.
        lines = [('Design', 'We enrolled both new and reused bricks.'),
                 ('Analysis', 'For the complete batch we measured day-end load by kiln.'),
                 ('Analysis', 'For reused bricks only we repeated the day-end load analysis.'),
                 ('Results', 'For the complete batch, day-end load was 62 N in kiln A and 59 N in kiln B.'),
                 ('Results', 'For reused bricks, day-end load was 59 N in kiln A and 62 N in kiln B.')]
        a, b = lines[3][1], lines[4][1]
        source = packet('404', 'Kiln load tests', lines)
        findings = [finding(b, ['S5'], 'S3', 'S1'), finding(a, ['S4'], 'S2', 'S1')]
        client = Local(([source], {'404': report(findings)}), [row(b, 'P1.F1'), row(a, 'P1.F2')])
        tr = execute(client, question='What loads were measured by kiln overall and for reused bricks?')
        for tag in ('map', 'write'):
            body = client.requests(tag)[0][1]
            self.assertIn(b + '\n    estimate=S5 method=S3 enrollment=S1', body)
            self.assertIn(a + '\n    estimate=S4 method=S2 enrollment=S1', body)
            self.assertLess(body.index('S2 [Analysis]'), body.index('S3 [Analysis]'))
        for i, (_, body, _) in enumerate(client.requests('verify')):
            self.assertIn(lines[2-i][1], body)
            self.assertNotIn(lines[1+i][1], body)
            self.assertNotIn((a, b)[i], body)
        self.assertEqual([s['text'] for s in tr['final']], [b, a])

    def test_review_can_report_interpretation_without_own_enrollment(self):
        interpretation = 'The editorial attributes the shorter queues to seasonal scheduling.'
        original = 'The station reports shorter queues on weekdays than on weekends.'
        lines = [('Review', original), ('Commentary', interpretation)]
        source = packet('505', 'Timetable commentary', lines, ['Review'])
        claims = [finding(original, ['S1'], attribution='S1'), finding(interpretation, ['S2'], attribution='S2')]
        client = Local(([source], {'505': report(claims, True)}), [row(interpretation, 'P1.F2')])
        tr = execute(client, question='How did the editorial interpret the station results?')
        self.assertIn(original, client.requests('map')[0][1])
        self.assertNotIn(original, client.requests('write')[0][1])
        self.assertIn('estimate=S2 method=- enrollment=- attribution=S2', client.requests('write')[0][1])
        self.assertIn('[Commentary] ' + interpretation, client.requests('verify')[0][1])
        self.assertEqual(pipeline.to_submission(tr)['references'][0]['ref_excerpt'],
                         'Timetable commentary ... ' + interpretation)

    def test_number_repair_and_long_method_keep_every_witness(self):
        long = 'The analysis of ' + 'tensile strength and color retention, ' * 12 + 'included only braided fabric.'
        lines = [('Design', 'We enrolled all fabrics.'), ('Methods', long),
                 ('Methods', 'We conducted the follow-up analysis.'), ('Methods', 'We used daylight.'),
                 ('Methods', 'We used a salt rinse.'), ('Methods', 'We used manual drying.'),
                 ('Results', 'Braided fabric retained 83% of its color.'), ('Results', 'The lower limit was 78%.')]
        claim = 'Braided fabric retained 83% of its color (lower limit 78%).'
        client = self.single(lines, finding(claim, ['S7'], 'S2', 'S1', 'S3', ['S4', 'S5', 'S6']))
        tr = execute(client)
        card, = tr['cards']
        self.assertTrue(card['repaired'])
        self.assertEqual(card['evidence'], ['S7', 'S8'])
        self.assertEqual(card['analysis_roles']['estimate'], ['S7'])
        self.assertEqual(set(card['context']), {'S1', 'S2', 'S3', 'S4', 'S5', 'S6'})
        for body in [client.requests(tag)[0][1] for tag in ('map', 'write', 'verify')] + [
                pipeline.to_submission(tr)['references'][0]['ref_excerpt']]:
            for _, line in lines:
                self.assertIn(line, body)

    def test_sections_cannot_witness_numbers_even_if_checker_passes(self):
        client = self.single([('Results 842', 'The fabric faded.')], finding('The fabric faded.', ['S1']),
                             'The fabric faded after 842 cycles.')
        with self.assertRaises(pipeline.FailedSynthesis) as error:
            execute(client)
        self.assertEqual(error.exception.trace['verify'][0]['problems'], 'numbers')
        self.assertIn('[Results 842]', client.requests('verify')[0][1])

    def test_scope_objection_repaired_only_after_clean_independent_vote(self):
        good = 'Among braided fabrics, color retention was 77%.'
        bad = 'Among all fabrics, color retention was 77%.'
        lines = [('Methods', 'We enrolled all fabrics.'), ('Methods', 'We analyzed braided fabrics only.'),
                 ('Results', 'Color retention was 77%.')]
        for last_vote in ('pass', 'unclear'):
            client = self.single(lines, finding('Reader wording not for verifier.', ['S3'], 'S2', 'S1'), bad)
            base = client.chat

            async def chat(messages, **kw):
                if kw['tag'] == 'repair':
                    return dict(old='all fabrics', new='braided fabrics')
                reply = await base(messages, **kw)
                if kw['tag'] == 'verify':
                    reply['scope'] = 'fail' if bad in messages[1]['content'] else last_vote
                return reply

            client.chat = chat
            if last_vote == 'pass':
                tr = execute(client)
                self.assertEqual(tr['final'][0]['text'], good)
            else:
                with self.assertRaises(pipeline.FailedSynthesis):
                    execute(client)
            original, revised = client.requests('verify')
            self.assertEqual(original[1].replace(bad, good), revised[1])
            self.assertNotIn('Reader wording', original[1])
            self.assertIn('analyzed braided fabrics', revised[1])
            self.assertNotIn('Issues:', revised[1])
