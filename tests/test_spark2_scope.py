"""Synthetic traces and scripted votes through the production exporter."""
import asyncio
from copy import deepcopy
import json
import unittest

from spark2 import pipeline, scope

BROAD = 'Among all randomized participants, North reduced delay by 8% versus control.'
NARROW = BROAD.replace('all randomized participants', 'participants with a sensor')
RECAP = 'Most reports conflict with the trials because delay increased by 3%.'
PRIMARY = 'Both trials found less delay with North than with control.'
POOLED = 'The pooled interaction estimate was 0.7.'
REMOVE = dict(action='remove', index=1, alternative=2, old='', new='', unit='')
EDIT = dict(action='narrow', index=1, alternative=0, old='all randomized participants',
            new='participants with a sensor', unit='1:s2')


def trace(text=RECAP, role='Systematic Review'):
    tr = dict(question='Do the trials agree on delay?', qid='example', cfg=dict(anchored_synthesis=True),
              plan=dict(notes='HIDDEN'), draft=['HIDDEN'], cards=[], packets=[],
              final=[dict(text=text, cards=['a']), dict(text=PRIMARY, cards=['b', 'c'])])
    for key in 'abc':
        unit = ('The summary reports a 3% increase on a different endpoint.' if key == 'a' else
                'North reduced delay versus control.')
        tr['cards'].append(dict(id=key, paper_key=key, claim='HIDDEN', study=dict(label='HIDDEN'),
                                publication_types=[role] if key == 'a' else [], context=[], evidence=['s1']))
        tr['packets'].append(dict(key=key, title=f'Report {key}', pmid=key, year=2030, authors=['Example'],
                                  units=[dict(id='s1', text=unit), dict(id='s2', text='HIDDEN')]))
    if text == BROAD:
        tr['cards'][0]['context'] = ['s2']
        tr['packets'][0]['units'][0]['text'] = 'North reduced delay by 8% versus control.'
        tr['packets'][0]['units'][1]['text'] = 'The subset comprised participants with a sensor.'
    return tr


class Script:
    def __init__(self, proposal, objection=None):
        self.calls, self.proposal, self.objection = [], proposal, objection

    async def chat(self, messages, **kw):
        tag = kw['tag']
        self.calls.append((tag, json.loads(messages[1]['content']), kw['retries']))
        if tag == 'scope_propose':
            return self.proposal
        if self.objection == tag:
            raise TimeoutError
        vote = dict.fromkeys(kw['schema']['required'], 'pass')
        if self.objection in vote:
            vote[self.objection] = 'unclear'
        return vote


class TestScope(unittest.TestCase):
    def apply(self, tr, proposal, objection=None, state='accept'):
        original = deepcopy(tr['final'])
        before = pipeline.to_submission(tr)
        client = Script(proposal, objection)
        asyncio.run(scope.refine(tr, client))
        after = pipeline.to_submission(tr)
        self.assertEqual(tr['scope_audit']['state'], state, tr['scope_audit'])
        if state != 'accept':
            self.assertEqual(original, tr['final'])
            self.assertEqual(before, after)
        self.assertNotIn('HIDDEN', str(client.calls))
        self.assertTrue(all(n == 1 for _, _, n in client.calls))
        self.assertEqual([x[0] for x in client.calls],
                         ['scope_propose', 'scope_local', 'scope_whole'][:len(client.calls)])
        if len(client.calls) == 3:
            pair = client.calls[-1][1]
            self.assertEqual(pair['before']['answer'], before['response_str'])
            if state == 'accept':
                self.assertEqual(pair['proposed']['answer'], after['response_str'])
                self.assertEqual(pair['proposed']['references'], after['references'])
        return after, client.calls

    def test_subset_in_linked_context_and_mixed_primary(self):
        tr = trace(BROAD, '')
        tr['final'][0]['text'] = BROAD[:-1] + ', while the other trial also found less delay.'
        tr['final'][0]['cards'].append('b')
        obj, calls = self.apply(tr, EDIT)
        self.assertIn(NARROW[:-1] + ', while the other trial also found less delay', obj['response_str'])
        self.assertEqual(obj['sentences'][0]['sentence1']['supported_citations'], ['1', '2'])
        self.assertEqual(calls[0][1]['routed'], [1])
        self.assertNotIn('Report c', str(calls[1]))
        self.assertIn('Report c', str(calls[2]))

    def test_remove_ancillary_recap_retains_later_primary_synthesis(self):
        tr = trace()
        obj, calls = self.apply(tr, REMOVE)
        self.assertEqual([r['record_id'] for r in obj['references']], ['PMID: b', 'PMID: c'])
        self.assertEqual(obj['sentences'], [dict(sentence1=dict(text=PRIMARY, supported_citations=['1', '2']))])
        self.assertEqual(tr['scope_audit']['original']['text'], RECAP)
        self.assertEqual(calls[1][1]['replacement']['text'], PRIMARY)
        asyncio.run(scope.refine(tr, Script(REMOVE)))
        self.assertEqual(tr['scope_audit']['state'], 'accept')

    def test_qualify_keeps_report_and_requires_same_source(self):
        tr = trace(BROAD, 'Secondary analysis')
        tr['final'][0]['text'] = 'Within NORTH, North reduced delay by 8% versus control.'
        tr['packets'][0]['units'][1]['text'] = 'In the sensor subset, we evaluated the response.'
        op = dict(EDIT, action='qualify', old='Within NORTH', new='sensor subset')
        answer, _ = self.apply(deepcopy(tr), op)
        self.assertIn('Within NORTH (sensor subset), North reduced delay by 8% versus control.',
                      answer['sentences'][0]['sentence1']['text'])
        self.apply(deepcopy(tr), op, 'scope', 'reject_local')
        self.apply(deepcopy(tr), op, 'preservation', 'reject_whole')
        for proposal in [dict(op, new='adult subset'), dict(op, unit='2:s2'),
                         dict(op, old='North'), dict(op, new='8% subgroup')]:
            self.apply(deepcopy(tr), proposal, state='error')
        tr['final'][0]['cards'].append('b')
        self.apply(tr, op, state='error')

    def test_local_and_whole_veto_both_operations(self):
        for op, text in [(EDIT, BROAD), (REMOVE, RECAP)]:
            for axis, state in [('arms', 'reject_local'), ('requested_coverage', 'reject_whole'),
                                ('source_binding', 'reject_whole'), ('coherence', 'reject_whole'),
                                ('scope_local', 'error'), ('scope_whole', 'error')]:
                with self.subTest(action=op['action'], axis=axis):
                    self.apply(trace(text), op, axis, state)

    def test_unique_pooled_interaction_and_mixed_primary_cannot_be_discarded(self):
        tr = trace(POOLED, 'Meta-Analysis')
        tr['question'] += ' What was the pooled interaction?'
        tr['packets'][0]['units'][0]['text'] = POOLED
        self.apply(deepcopy(tr), dict(REMOVE, action='keep', index=0, alternative=0), state='keep')
        self.apply(deepcopy(tr), REMOVE, 'alternative_covers_requested', 'reject_local')
        self.apply(deepcopy(tr), REMOVE, 'no_unique_loss', 'reject_whole')
        tr['final'][0].update(cards=['b', 'a'], text='North reduced delay and the pooled interaction was 0.7.')
        self.apply(tr, REMOVE, 'entirely_auxiliary', 'reject_local')

    def test_invalid_target_unlinked_scope_substitutions_and_last_answer(self):
        for edit in [dict(EDIT, index=2), dict(EDIT, unit='1:s9'), dict(EDIT, new='invented subset'),
                     dict(EDIT, old='8%', new='3%'), dict(EDIT, old='North', new='control', unit='1:s1'),
                     dict(EDIT, old=BROAD, new=NARROW), dict(REMOVE, alternative=1)]:
            with self.subTest(edit=edit):
                _, calls = self.apply(trace(BROAD), edit, state='error')
                self.assertEqual(len(calls), 1)
        tr = trace()
        tr['final'].pop()
        self.apply(tr, REMOVE, state='error')
        tr = trace()
        tr['final'].pop(0)
        self.assertFalse(self.apply(tr, REMOVE, state='not_routed')[1])
