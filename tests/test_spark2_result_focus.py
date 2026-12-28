"""Synthetic CPU contracts for the T5.1 map boundary and delivered answer."""
import json
import unittest
from copy import deepcopy

from spark2 import analysis_roles, result_focus
from spark2.pipeline import FailedSynthesis, Pipeline, to_submission


T5 = dict(bound_throughput=True, outcome_relations=True, relation_context=True,
          anchored_synthesis=True, secondary_scope=True, subset_witness=True,
          scope_binding=True, scope_bridge=True, analysis_roles=True)
FOCUS = dict(T5, result_focus=True)
QUESTION = 'Do the networks agree on delay direction and statistical support?'
PLAN = dict(question_type='other', queries=['network delays'], entity_expansions=[],
            facets=[dict(id='f1', need='Compare delay estimates and uncertainty across networks')])
A, B, C = 'P1.F1', 'P2.F1', 'P3.F1'
ARM = 'Eligible hill and coast stations used relay via cable or direct routing for 6 weeks.'
METHOD = 'The analysis of delay across stations was stratified by terrain.'
LEFT = 'For eligible stations, relay via cable for 6 weeks versus direct routing reduced delay by 4 ms (interval 2 to 6 ms).'
RIGHT = 'On the island network relay versus direct routing suggested a decrease in delay of 3 ms (interval −1 to 7 ms).'
SYN = 'Both networks favored relay for delay, but only the mainland estimate excluded no change.'
OTHER = 'Delay estimates favored relay in both networks; statistical support differed.'


def packet(index, title, method, result, protocol=ARM):
    units = [dict(id=f'S{i}', section=section, text=text) for i, (section, text) in enumerate(
        [('Methods', protocol), ('Methods', method), ('Results', result)], 1)]
    return dict(key=str(index), pmid=str(index), pmcid='', year=2020, fulltext=False, rank=index,
                title=title, journal='Engineering', authors=['West A'], pub_types=['Report'], units=units)


def response(p):
    return dict(study=dict(label='', design='report'), findings=[dict(
        evidence=['S3'], method='S2', enrollment='S1', attribution='', context=[],
        claim=p['units'][2]['text'], facets=['f1'])])


def finding(cid, text, scope='other', role='direct', conditions=''):
    return dict(role=role, scope=scope, cards=[cid], point=text, conditions=conditions)


def endpoint(*results, name='delay', compare='direction and support'):
    return dict(endpoint=name, compare=compare, results=list(results))


def evidence(*groups):
    return dict(notes='', anchor_papers=[dict(paper='P1', why='direct')], facet_status=[],
                endpoints=list(groups), missing=[], followup_queries=[])


def line(text, *ids):
    return dict(text=text, cards=list(ids))


def relation(coverage, replace=0, text=OTHER):
    return dict(outcomes=[dict(endpoint='delay', aspect='direction', comparison='mixed_significance',
                               cards=[A, B], coverage=coverage, text=text)], replace=replace)


class Script:
    """No client, index or corpus. Record full requests and reject unexpected work in tests."""
    def __init__(self, summary=SYN):
        self.calls = []
        self.packets = [packet(1, 'Mainland', METHOD, LEFT),
                        packet(2, 'Island', 'All island stations were analyzed.', RIGHT)]
        self.mapping = evidence(endpoint(finding(A, LEFT, 'across_factor', conditions='cable for 6 weeks'),
                                         finding(B, RIGHT)))
        self.write = dict(E1=dict(synthesis=line(summary, A, B) if summary else line(''),
                                  findings=[line(LEFT, A), line(RIGHT, B)]))
        self.proposal = dict(outcomes=[], replace=0)
        self.scope = dict(action='keep', index=0, alternative=0, old='', new='', unit='')
        self.veto = {}
        self.edit = dict(old='', new='')
        self.objection = None

    def requests(self, tag):
        return [messages for messages, args in self.calls if args['tag'] == tag]

    async def chat(self, messages, **kw):
        self.calls.append(deepcopy((messages, kw)))
        tag = kw['tag']
        if tag == 'plan':
            return deepcopy(PLAN)
        if tag == 'read':
            return response(next(p for p in self.packets if f"Title: {p['title']}\n" in messages[1]['content']))
        if tag == 'map':
            if 'endpoints' not in kw['schema']['properties']:
                return dict(notes='', key_points=[dict(kind='finding', point=LEFT, cards=[A])],
                            conflicts=[], missing=[], followup_queries=[])
            return deepcopy(self.mapping)
        if tag == 'write':
            if 'sentences' in kw['schema']['properties']:
                return dict(sentences=[line(LEFT, A)])
            return deepcopy(self.write)
        if tag == 'relation_propose':
            return deepcopy(self.proposal)
        if tag == 'scope_propose':
            return deepcopy(self.scope)
        if tag == 'repair':
            return self.edit
        if tag not in ('verify', 'relation_local', 'relation_whole', 'scope_local', 'scope_whole'):
            raise AssertionError(tag)
        vote = dict.fromkeys(kw['schema']['required'], 'pass')
        if 'level_support' in vote:
            vote.update(level_support='no_level', effect_difference='not_asserted')
        if tag == 'verify' and self.objection and messages[1]['content'].startswith('Statement: ' + self.objection):
            vote['level_support'] = 'factor_only'
        if tag == 'verify' and messages[1]['content'].startswith('Statement: Significance proves'):
            vote['effect_difference'] = 'unsupported'
        if tag in self.veto:
            vote[self.veto[tag]] = 'unclear'
        return vote


async def fresh(client, cfg=FOCUS):
    pipe = Pipeline(client, None, None, cfg)
    pipe._retrieve_sync = lambda *args: ([], deepcopy(client.packets))
    return await pipe.run('net', QUESTION)


async def replay(client, frozen, cfg=FOCUS):
    return await Pipeline(client, None, None, cfg).run_from_map(frozen)


class MapBoundary(unittest.IsolatedAsyncioTestCase):
    async def test_same_reader_same_production_path_and_actual_export(self):
        with self.assertRaisesRegex(ValueError, 'requires analysis_roles'):
            Pipeline(None, None, None, dict(result_focus=True))
        baseline, disabled, enabled = Script(), Script(), Script()
        original = await fresh(baseline, T5)
        await fresh(disabled, dict(T5, result_focus=False))
        self.assertEqual(baseline.calls, disabled.calls)
        live = await fresh(enabled)
        self.assertEqual(enabled.calls[:3], baseline.calls[:3])
        self.assertEqual(enabled.calls[1][1]['schema'], analysis_roles.READ)
        self.assertEqual(live['cards'], original['cards'])
        saved = json.loads(json.dumps(original))
        saved.update(map='OLD_MAP', map_round1='OLD_MAP', draft='OLD_DRAFT', final='OLD_ANSWER',
                     evaluation='OLD_SCORE', cfg={'followup': False}, scope_audit={'state': 'OLD_SCOPE'})
        # A completed trace appends round-two packets and cards to the same lists.
        later = packet(3, 'OLD_FOLLOWUP', 'OLD_FOLLOWUP', 'OLD_FOLLOWUP')
        saved['packets'].append(later)
        saved['cards'].append(dict(id=C, paper_key='3', claim='OLD_FOLLOWUP'))
        saved['followup'] = dict(queries=['OLD_QUERY'], reads=[dict(key='3')])
        saved['reads'][0]['out'] = 'OLD_READ'
        untouched = deepcopy(saved)
        client = Script()
        tr = await replay(client, saved)
        self.assertEqual(saved, untouched)
        self.assertNotIn('OLD_', json.dumps([client.calls, tr]))
        self.assertEqual(client.calls, enabled.calls[3:])
        self.assertEqual(tr['packets'], saved['packets'][:2])
        self.assertEqual(tr['cards'], saved['cards'][:2])
        self.assertEqual(tr['plan'], saved['plan'])
        self.assertEqual(to_submission(live), to_submission(tr))
        self.assertEqual(tr['scope_audit']['state'], 'keep')
        self.assertEqual(tr['relation_audit']['state'], 'keep')
        row = to_submission(tr, submission_id='cpu')
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2'])
        self.assertIn(ARM, row['references'][0]['ref_excerpt'])
        self.assertIn(METHOD, row['references'][0]['ref_excerpt'])
        self.assertIn('cable for 6 weeks', row['response_str'])
        for stage in ('map', 'write', 'verify', 'scope_propose', 'relation_propose'):
            self.assertIn(result_focus.BINDING, client.requests(stage)[0][0]['content'])
        for req in client.requests('verify'):
            self.assertNotIn('across_factor', req[1]['content'])
            self.assertNotIn('identity hint', req[1]['content'])
            self.assertIn('Publication types: Report', req[1]['content'])

    async def test_abort_new_followup_even_if_old_followup_exists(self):
        frozen = await fresh(Script(), T5)
        frozen['followup'] = dict(queries=['old'], reads=[])
        for missing in ([], ['another network']):
            client = Script()
            client.mapping.update(missing=missing, followup_queries=['new request'])
            with self.assertRaisesRegex(FailedSynthesis, 'unavailable followup') as caught:
                await replay(client, frozen)
            self.assertEqual([k['tag'] for _, k in client.calls], ['map'])
            tr = caught.exception.trace
            self.assertEqual(tr['map_round1']['followup_queries'], ['new request'])
            with self.assertRaises(ValueError):
                to_submission(tr)
        del frozen['reads']
        with self.assertRaisesRegex(FailedSynthesis, 'isolate'):
            await replay(Script(), frozen)

    async def test_already_projected_and_bad_witness(self):
        full = await fresh(Script(), T5)
        boundary = {k: full[k] for k in ('qid', 'question', 'plan', 'cards', 'packets')}
        tr = await replay(Script(), boundary, T5)
        self.assertEqual(to_submission(full), to_submission(tr))
        boundary['cards'][0]['role_sources']['S3'] = ('Results', 'different source')
        client = Script()
        with self.assertRaisesRegex(FailedSynthesis, 'witness mismatch'):
            await replay(client, boundary)
        self.assertFalse(client.calls)

    async def test_live_followup_still_reads_and_remaps(self):
        client = Script()
        client.packets.append(packet(3, 'Harbor', 'All ports', 'Relay shortened delay at ports.'))
        def retrieve(*args):
            if len(args) == 2:
                return [], client.packets[:2]
            self.assertEqual(args[3], ['port delay'])
            client.mapping['followup_queries'] = []
            client.mapping['endpoints'][0]['results'].append(finding(C, 'Ports'))
            client.write['E1']['findings'].append(line('Relay shortened delay at ports.', C))
            return [], client.packets[2:]
        pipe = Pipeline(client, None, None, FOCUS)
        pipe._retrieve_sync = retrieve
        client.mapping.update(missing=['ports'], followup_queries=['port delay'])
        tr = await pipe.run('ports', QUESTION)
        self.assertEqual(len(client.requests('map')), 2)
        self.assertEqual(tr['followup']['queries'], ['port delay'])
        self.assertEqual(len(to_submission(tr)['references']), 3)
        projected = await replay(Script(), tr)
        self.assertEqual(len(projected['cards']), 2)
        self.assertEqual(len(projected['packets']), 2)


class ResultFocus(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.base = await fresh(Script(), T5)

    async def test_false_level_needs_independent_recheck(self):
        for block in (False, True):
            client = Script('')
            bad = 'For hill stations, relay via cable for 6 weeks versus direct routing reduced delay by 4 ms (interval 2 to 6 ms).'
            client.write['E1']['findings'][0] = line(bad, A)
            client.objection = bad
            client.edit = dict(old='hill stations', new='eligible stations')
            if block:
                # Reject the proposed repair independently while retaining the other result.
                client.edit = dict(old='hill stations', new='hill stations across terrain')
                client.objection = 'For hill stations'
            tr = await replay(client, self.base)
            self.assertEqual(len(client.requests('verify')), 3)
            self.assertEqual(len(client.requests('repair')), 1)
            self.assertEqual(tr['verify'][0]['axes']['scope'], 'pass')
            self.assertEqual(tr['verify'][0]['problems'], 'scope')
            self.assertEqual(tr['verify'][0]['recheck']['level_support'], 'factor_only' if block else 'no_level')
            self.assertNotIn(bad, to_submission(tr)['response_str'])
            self.assertEqual([s['text'] for s in tr['final']], [RIGHT] if block else [LEFT, RIGHT])

    async def test_different_significance_is_not_a_different_effect(self):
        client = Script('Significance proves that the two network effects differ.')
        tr = await replay(client, self.base)
        self.assertEqual(tr['verify'][0]['problems'], 'strength')
        self.assertEqual([s['text'] for s in tr['final']], [LEFT, RIGHT])
        vote = dict(tr['verify'][0]['axes'], effect_difference='direct_test', level_support='bound_level')
        self.assertEqual(result_focus.issues(vote), [])
        self.assertEqual(result_focus.issues(dict(vote, arms='fail')), ['arms'])
        self.assertEqual(result_focus.issues(dict(vote, effect_difference='unclear')), ['strength'])
        del vote['level_support']
        with self.assertRaises(ValueError):
            result_focus.issues(vote)

    async def test_nonredundant_pool_and_test_same_card(self):
        client = Script()
        pool = 'Pooled yield increased by 8 kg.'
        test = 'The interaction test for irrigation gave p=0.42.'
        client.packets = [packet(1, 'Plots', 'Yield was pooled across regions.', pool + ' ' + test,
                                 'Only mature plots were eligible.')]
        client.mapping = evidence(endpoint(finding(A, pool, role='pooled'), finding(A, test, role='interaction'),
                                           name='yield', compare=''))
        client.write = dict(E1=dict(findings=[line(pool, A), line(test, A)]))
        client.scope = dict(action='remove', index=2, alternative=1, old='', new='', unit='')
        pipe = Pipeline(client, None, None, FOCUS)
        pipe._retrieve_sync = lambda *args: ([], client.packets)
        tr = await pipe.run('plots', 'What were the pooled yield and interaction test?')
        self.assertEqual(tr['scope_audit']['state'], 'protected_result')
        self.assertTrue(result_focus.protected(dict(tr['final'][1], text='The interaction was inconclusive.'),
                                               tr['final'][0], tr['map']))
        self.assertEqual([s['text'] for s in tr['final']], [pool, test])
        self.assertIn(test, to_submission(tr)['references'][0]['ref_excerpt'])
        self.assertEqual(len(client.requests('verify')), 2)
        self.assertNotIn('synthesis', next(k['schema'] for _, k in client.calls if k['tag'] == 'write')
                         ['properties']['E1']['properties'])

    async def test_merge_repeat_endpoint_preserve_distinct_results_and_bound_citations(self):
        client = Script()
        first = client.mapping['endpoints'][0]
        client.mapping['endpoints'].append(dict(first, endpoint=' DELAY '))
        client.mapping['endpoints'].append(endpoint(finding(B, 'coast only', 'within_level'),
                                                    name='island power', compare=''))
        client.write['E2'] = dict(findings=[line('Invented power.', A)])
        tr = await replay(client, self.base)
        self.assertEqual(len(tr['map']['key_points']), 3)
        self.assertNotIn('Invented power', to_submission(tr)['response_str'])
        self.assertEqual(sum(s['synthesis'] for s in tr['final']), 1)
        schema = next(k['schema'] for _, k in client.calls if k['tag'] == 'write')
        self.assertEqual(schema['required'], ['E1', 'E2'])
        self.assertIn('within_level', client.requests('write')[0][1]['content'])
        client.mapping = evidence(endpoint(finding('P1', 'paper only')))
        with self.assertRaisesRegex(FailedSynthesis, 'unbound result'):
            await replay(client, self.base)

    async def test_many_requested_conditions_do_not_disable_scope_or_trim_to_a_quota(self):
        client = Script()
        readings = [f'At checkpoint {i}, the adjusted tide height was {i+20} cm.' for i in range(1, 16)]
        client.packets = [packet(1, 'Tidal array', 'The estimate was stratified by basin.',
                                 ' '.join(readings), 'Only coastal gauges were included.')]
        client.mapping = evidence(endpoint(*(finding(A, text, 'across_factor') for text in readings),
                                           name='tide height', compare=''))
        client.write = dict(E1=dict(findings=[line(text, A) for text in readings]))
        pipe = Pipeline(client, None, None, FOCUS)
        pipe._retrieve_sync = lambda *args: ([], client.packets)
        tr = await pipe.run('tide', 'Report the adjusted height at each checkpoint.')
        self.assertEqual(len(to_submission(tr)['sentences']), len(readings))
        self.assertEqual(len(client.requests('verify')), len(readings))
        self.assertEqual(tr['scope_audit']['state'], 'keep')

    async def test_no_unchecked_fallback(self):
        client = Script()
        client.veto['verify'] = 'strength'
        with self.assertRaises(FailedSynthesis) as caught:
            await replay(client, self.base)
        self.assertEqual(caught.exception.trace['final'], [])
        with self.assertRaises(ValueError):
            to_submission(caught.exception.trace)

    async def test_structural_repeat_and_unsafe_replacement_refused(self):
        for proposal in (relation('missing'), relation('misdirected'), relation('misdirected', 2),
                         relation('covered'), relation('insufficient')):
            client = Script()
            client.proposal = proposal
            tr = await replay(client, self.base)
            self.assertEqual([s['text'] for s in tr['final']], [SYN, LEFT, RIGHT])
            self.assertIn(tr['relation_audit']['state'], ('keep', 'reject_structure'))
            self.assertFalse(client.requests('relation_bind'))
            self.assertFalse(client.requests('relation_local'))
        client = Script('The mainland included 47 stations.')
        client.packets[0]['units'][0]['text'] += ' The mainland included 47 stations.'
        client.proposal = relation('misdirected', 1)
        tr = await fresh(client)
        self.assertEqual(tr['relation_audit']['error'], 'unique_synthesis_evidence')

    async def test_missing_or_correct_in_place_local_and_whole_required(self):
        for present in (False, True):
            for veto, state in ((None, 'accept'), ('relation_local', 'reject_local'), ('relation_whole', 'reject_whole')):
                client = Script(SYN if present else '')
                client.proposal = relation('misdirected' if present else 'missing', int(present))
                if veto:
                    client.veto[veto] = 'necessary_change' if veto == 'relation_whole' else 'strength'
                tr = await replay(client, self.base)
                self.assertEqual(tr['relation_audit']['state'], state, tr['relation_audit'])
                summary = ([SYN] if present else []) if veto else [OTHER]
                self.assertEqual([s['text'] for s in tr['final']], summary + [LEFT, RIGHT])
                self.assertEqual(len(client.requests('relation_whole')), int(veto != 'relation_local'))
                self.assertEqual(len(client.requests('relation_local')), 1)
                self.assertNotIn('coverage', client.requests('relation_local')[0][1]['content'])
                self.assertEqual(len(to_submission(tr)['references']), 2)

    async def test_scope_gates_still_see_factor_rule_and_rollback(self):
        client = Script('')
        client.write['E1']['findings'][0] = line(LEFT.replace('eligible stations', 'stations'), A)
        client.scope = dict(action='narrow', index=1, alternative=0, old='stations', new='coast stations', unit='1:S1')
        client.veto['scope_whole'] = 'no_unique_loss'
        tr = await replay(client, self.base)
        self.assertEqual(tr['scope_audit']['state'], 'reject_whole', tr['scope_audit'])
        self.assertIn(result_focus.BINDING, client.requests('scope_local')[0][0]['content'])
        self.assertIn(result_focus.BINDING, client.requests('scope_whole')[0][0]['content'])
        self.assertNotIn('coast stations', to_submission(tr)['sentences'][0]['sentence1']['text'])
