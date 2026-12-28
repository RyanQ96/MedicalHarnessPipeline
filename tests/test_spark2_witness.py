"""CPU-only integration tests with invented papers, search results and model replies."""
import asyncio
import unittest
from copy import deepcopy

from spark2 import pipeline, prompts, throughput, witness


CFG = dict(bound_throughput=True, study_witness=True)
QUESTION = 'Compare ORBIT-7 (2019) and ORBIT-9 (2021) for recovery.'
PLAN = dict(question_type='named_trial_comparison', facets=[dict(id='a', need='recovery by trial')],
            queries=['early recovery', 'late recovery', 'recovery trial'], year_min=None, year_max=None,
            entity_expansions=[dict(entity=name, expansion=setting, content_query=setting,
                                    year=year, named_study=True)
                               for name, setting, year in [('ORBIT-7', 'rural clinics', 2019),
                                                           ('ORBIT-9', 'urban clinics', 2021)]])
RESULT = 'Recovery was 61% versus 43% at discharge.'
METHOD = 'Adults in rural clinics were randomly assigned to novalorin or placebo.'
REGISTRY = 'ORBIT-7 ClinicalTrials.gov number, NCT12345678.'
BACKGROUND = 'ORBIT-9 also studied recovery with othermedicine.'
TEXT = 'In ORBIT-7 (2019), recovery at discharge was 61% with novalorin versus 43% with placebo.'


def paper(key, title, year, *lines):
    return dict(key=key, pmid=key, pmcid=None, title=title, year=year, authors=['Example Z'],
                pub_types=[], fulltext=False, journal='Mock', abstract='',
                units=[dict(id=f'S{i}', text=text, section=section, src='abstract')
                       for i, (section, text) in enumerate(lines, 1)])


def papers():
    return [paper('a', 'Treatment at rural clinics', 2019, ('Background', BACKGROUND),
                  ('Methods', METHOD), ('Results', RESULT), ('Registry', REGISTRY)),
            paper('b', 'Systematic review of recovery', 2024, ('Results', 'In ORBIT-7, recovery was 61% versus 43% at discharge.')),
            paper('c', 'ORBIT-9 treatment at urban clinics', 2021,
                  ('Methods', METHOD.replace('rural', 'urban')), ('Results', RESULT))]


class Search:
    def __init__(self, docs):
        self.docs, self.windows = docs, []

    def multi_search(self, queries, **kwargs):
        docs = self.docs if queries == ['urban recovery'] else self.docs[:2]
        return [(d['key'], 1., d) for d in docs]

    def phrase_search(self, *args):
        return []

    def pubmed_search(self, *args):
        return []

    def packet(self, doc, query, **kwargs):
        self.windows.append(kwargs)
        return deepcopy(doc)

    def score(self, query, texts):
        return [1.] * len(texts)


def read(label='ORBIT-7', ids=('S2',), evidence='S3', role='primary'):
    study = dict(label=label, design='systematic review' if role == 'synthesis' else 'randomized controlled trial',
                 population='adults', intervention_or_exposure='novalorin', comparator='placebo',
                 follow_up='discharge', role=role, witness=list(ids))
    finding = dict(evidence=[evidence], context=[], claim=RESULT, facets=['f1'])
    return dict(study=study, findings=[dict(finding, evidence=['nonexistent']), finding])


def mapping(ids, follow=False):
    return dict(anchor_papers=[dict(paper='P1', why='direct')], notes='', facet_status=[],
                key_points=[dict(kind='comparison', point='Compare recovery', cards=ids)], conflicts=[],
                missing=['urban clinics'] if follow else [], followup_queries=['urban recovery'] if follow else [])


def vote(*names, **axes):
    return dict(dict.fromkeys(throughput.AXES, 'pass'), names=list(names), **axes)


class Model:
    def __init__(self, **answers):
        self.answers, self.calls = answers, []

    async def chat(self, messages, **kwargs):
        tag = kwargs['tag']
        self.calls.append((tag, messages, kwargs))
        item = self.answers[tag].pop(0)
        if isinstance(item, Exception):
            raise item
        return deepcopy(item)


class WitnessTests(unittest.TestCase):
    def test_compact_switch_leaves_each_generation_path_unchanged(self):
        for t3 in (False, True):
            upstream = []
            for compact in (False, True):
                response = read()
                if not t3:
                    response['study'].pop('role')
                    response['study'].pop('witness')
                verdict = vote(['ORBIT-7', '2019', 'novalorin'])
                if compact or not t3:
                    verdict.pop('names')
                if compact:
                    verdict['intervention'] = 'pass'
                search = Search(papers()[:1])
                model = Model(plan=[PLAN], read=[response], map=[mapping(['P1.F2'])],
                              write=[dict(sentences=[dict(text=TEXT, cards=['P1.F2'])])], verify=[verdict])
                cfg = dict(CFG, study_witness=t3, compact_verify=compact)
                tr = asyncio.run(pipeline.Pipeline(model, search, search, cfg).run('mock', QUESTION))
                self.assertEqual(tr['final'][0]['text'], TEXT)
                self.assertEqual([c[0] for c in model.calls], ['plan', 'read', 'map', 'write', 'verify'])
                upstream.append(model.calls[:-1])
            self.assertEqual(upstream[0], upstream[1])

    def test_opt_in_only(self):
        self.assertFalse(pipeline.Pipeline(None, None, None).cfg['study_witness'])
        self.assertIsNone(pipeline.Pipeline(None, None, None, dict(bound_throughput=True)).witness)
        for override in ('bound_throughput', 'verify', 'identity_guard', 'label_check', 'followup', 'anchors'):
            with self.assertRaises(ValueError):
                pipeline.Pipeline(None, None, None, {**CFG, override: False})
        self.assertNotIn('witness', throughput.READ['properties']['study']['required'])
        self.assertNotIn('names', throughput.CHECK['required'])
        self.assertNotIn('enum', prompts.WRITE_SCHEMA['properties']['sentences']['items']['properties']['cards']['items'])
        pipe = pipeline.Pipeline(None, None, None, CFG)
        self.assertEqual((pipe.cfg['n_read'], pipe.cfg['n_read_followup']), (30, 8))

    def test_run_followup_remap_write_verify_and_export(self):
        search = Search(papers())
        ids = ['P1.F2', 'P3.F2']
        comparison = ('In ORBIT-7 (2019) and ORBIT-9 (2021), recovery at discharge was 61% with novalorin '
                      'versus 43% with placebo in each trial.')
        model = Model(plan=[PLAN], read=[read(), read('ORBIT-7', [], 'S1', 'synthesis'),
                                         read('', ['S1'], 'S2')],
                      map=[mapping(['P1.F2'], True), mapping(ids)],
                      write=[dict(sentences=[dict(text=comparison, cards=ids)])],
                      verify=[vote(['ORBIT-7', '2019', 'novalorin'], ['ORBIT-9', '2021', 'novalorin'])])
        pipe = pipeline.Pipeline(model, search, search, dict(CFG, n_read=2, n_read_followup=1, per_facet=1))
        tr = asyncio.run(pipe.run('mock', QUESTION))
        row = pipeline.to_submission(tr)
        self.assertEqual([x[0] for x in model.calls], ['plan', 'read', 'read', 'map', 'read', 'map', 'write', 'verify'])
        self.assertEqual(search.windows, [dict(n_passages=6, max_units=60)] * 3)
        self.assertEqual([c['id'] for c in tr['cards']], ['P1.F2', 'P2.F2', 'P3.F2'])
        self.assertNotIn('ORBIT-7', tr['cards'][1]['study']['label'])
        self.assertEqual(tr['cards'][2]['study']['label'], 'ORBIT-9')
        self.assertEqual(tr['cards'][0]['context'], ['S2', 'S4'])
        for tag, messages, kw in model.calls:
            self.assertEqual(messages[0]['content'], getattr(witness, ('CHECK' if tag == 'verify' else tag.upper()) + '_INSTRUCTION'))
            body = messages[1]['content']
            if tag == 'read':
                self.assertIn('ORBIT-7 | report year 2019 | rural clinics', body)
                self.assertIn('ORBIT-9 | report year 2021 | urban clinics', body)
                self.assertEqual(kw['max_tokens'], 3000)
            if tag in ('map', 'write', 'verify'):
                self.assertIn(REGISTRY, body)
                self.assertIn(METHOD, body)
                self.assertNotIn(BACKGROUND, body)
            if tag == 'write':
                self.assertNotIn('Systematic review', body)
                self.assertEqual(kw['schema']['properties']['sentences']['items']['properties']['cards']['items']['enum'], ids)
            if tag == 'verify':
                self.assertNotIn('search clues', body)
                self.assertEqual(kw['retries'], 1)
        self.assertEqual(row['sentences'], [dict(sentence1=dict(text=comparison, supported_citations=['1', '2']))])
        self.assertEqual(row['references'][0]['ref_excerpt'], ' ... '.join([papers()[0]['title'], METHOD, RESULT, REGISTRY]))
        self.assertEqual(row['references'][1]['ref_excerpt'], ' ... '.join([papers()[2]['title'], METHOD.replace('rural', 'urban'), RESULT]))
        self.assertFalse(tr['export']['identity_units'])

    def single(self, text, votes, repair='', doc=None):
        search = Search([doc or papers()[0]])
        self.model = Model(plan=[PLAN], read=[read()], map=[mapping(['P1.F2'])],
                           write=[dict(sentences=[dict(text=text, cards=['P1.F2'])])],
                           verify=votes, repair=[dict(revised=repair)])
        return asyncio.run(pipeline.Pipeline(self.model, search, search, CFG).run('mock', QUESTION))

    def test_source_spelling_requires_repaired_text_and_new_check(self):
        typo = TEXT.replace('novalorin', 'novalroin')
        tr = self.single(typo, [vote(['novalroin']), vote(['novalorin'])], TEXT)
        self.assertEqual(tr['verify'][0]['problems'], 'arms')
        self.assertEqual([x[0] for x in self.model.calls][-3:], ['verify', 'repair', 'verify'])
        self.assertEqual(tr['final'][0]['verify_action'], 'revise')
        self.assertEqual(pipeline.to_submission(tr)['sentences'][0]['sentence1']['text'], TEXT)
        for recheck in (vote(['novalorin'], scope='unclear'), vote(['ORBIT-9']), RuntimeError('offline')):
            with self.assertRaisesRegex(RuntimeError, 'no independently supported'):
                self.single(typo, [vote(['novalroin']), recheck], TEXT)

    def test_no_question_packet_or_author_only_identity(self):
        doc = papers()[0]
        doc['units'].pop()
        doc['authors'].append('ORBIT-7 Investigators')
        for sentence in [TEXT, TEXT.replace('ORBIT-7', 'ORBIT-9')]:
            with self.assertRaisesRegex(RuntimeError, 'no independently supported'):
                self.single(sentence, [vote([])], doc=doc)
        desc = TEXT.replace('ORBIT-7 (2019)', 'the 2019 rural clinic trial')
        tr = self.single(TEXT, [vote(['ORBIT-7']), vote(['2019'])], desc, doc)
        self.assertEqual(tr['final'][0]['text'], desc)
        self.assertNotIn('ORBIT-7', tr['cards'][0]['study']['label'])
        self.assertNotIn('ORBIT-9', pipeline.to_submission(tr)['references'][0]['ref_excerpt'])

    def test_methods_only_identity_and_allocation(self):
        doc = papers()[0]
        doc['units'].pop()
        doc['units'].append(dict(id='S8', text='In ORBIT-7 we randomized adults at rural clinics.',
                                 section='Methods', src='abstract'))
        study = witness.bind(read(ids=['S8', 'S99'])['study'], doc, PLAN)
        self.assertEqual(study['label'], 'ORBIT-7')
        self.assertEqual(set(study['witness']), {'S8', 'S2'})
        doc['units'][-1]['text'] = 'We used eligibility criteria from ORBIT-7.'
        self.assertNotIn('ORBIT', witness.bind(read('')['study'], doc, PLAN)['label'])

    def test_even_positive_votes_cannot_override_local_checks(self):
        for sentence, verdict in [(TEXT.replace('61%', '87%'), vote([])),
                                  (TEXT.replace('2019', '2021'), vote(['2021'])),
                                  (TEXT.replace('2019', '2021'), vote([])),
                                  (TEXT.replace('novalorin', 'novalroin'), vote([])),
                                  (TEXT.replace('novalorin', 'othermedicine'), vote(['othermedicine'])),
                                  (TEXT, vote()), (TEXT, vote(['novalorin'], identity='unclear')),
                                  (TEXT, vote(['novalorin'], strength='fail')), (TEXT, {})]:
            with self.subTest(sentence=sentence, verdict=verdict):
                with self.assertRaisesRegex(RuntimeError, 'no independently supported'):
                    self.single(sentence, [verdict])

    def test_ambiguity_and_wrong_source(self):
        doc = papers()[0]
        doc['units'][0]['section'] = 'Methods'
        study = witness.bind(read()['study'], doc, PLAN)
        self.assertNotIn('ORBIT', study['label'])
        a, _, b = papers()
        model = Model(read=[read(), read('', ['S1'], 'S2')])
        pipe = pipeline.Pipeline(model, None, None, CFG)
        cards = {}
        for i, pk in enumerate([a, b], 1):
            _, rows = asyncio.run(pipe.read('mock', QUESTION, PLAN, pk, i))
            cards[rows[0]['id']] = rows[0]
        text = 'ORBIT-7 (2019) and ORBIT-9 (2021) both studied novalorin.'
        sent = dict(text=text, cards=list(cards))
        self.assertIn('identity', witness.issues(vote(['ORBIT-9'], ['ORBIT-7']), text, sent, cards,
                                                {'a': a, 'c': b}, PLAN, {}))
        typo = text.replace('novalorin', 'novalroin')
        self.assertIn('arms', witness.issues(vote([], []), typo, sent, cards, {'a': a, 'c': b}, PLAN, {}))

    def test_no_cross_paper_borrowing_from_review(self):
        a, review, _ = papers()
        a['units'].pop()
        review['units'][0]['text'] += ' The intervention was othermedicine.'
        model = Model(plan=[PLAN], read=[read(), read('', [], 'S1', 'synthesis')],
                      map=[mapping(['P1.F2', 'P2.F2'])],
                      write=[dict(sentences=[dict(text=TEXT.replace('novalorin', 'othermedicine'),
                                                   cards=['P1.F2', 'P2.F2'])])],
                      verify=[vote(['ORBIT-7', 'othermedicine'], [])], repair=[dict(revised='')])
        search = Search([a, review])
        with self.assertRaisesRegex(RuntimeError, 'no independently supported'):
            asyncio.run(pipeline.Pipeline(model, search, search, CFG).run('mock', QUESTION))
        self.assertEqual(model.calls[-1][0], 'repair')
        self.assertIn('Issues: identity,arms', model.calls[-1][1][1]['content'])
