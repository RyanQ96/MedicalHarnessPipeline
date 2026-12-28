import asyncio
from copy import deepcopy
import json
import unittest

from spark2 import relations as r


def fixture():
    data = dict(question='Do these trials agree on recovery after reverse filtration?', qid='sample',
                plan={}, cfg=dict(bound_throughput=True, outcome_relations=True, relation_context=True),
                cards=[], packets=[], final=[])
    for i, agent in enumerate(['Northfilter', 'Southfilter'], 1):
        claim = f'In study {i}, {agent} led to faster recovery than control.'
        data['cards'].append(dict(id=f'P{i}.F1', paper_key=agent, claim=claim,
                                  study=dict(label=agent, intervention_or_exposure=agent),
                                  evidence=['s1'], context=[], title=agent))
        data['packets'].append(dict(key=agent, title=agent, year=2010, authors=['Example A'], pmid=str(i),
            units=[dict(id='s1', text=claim), dict(id='s2', text='Unrelated discussion'),
                   dict(id='s3', text=f'{agent} uses reverse filtration.'),
                   dict(id='s4', text='Otherfilter uses reverse filtration.')]))
        data['final'].append(dict(text=claim, cards=[f'P{i}.F1']))
    return data


class Check:
    def __init__(self, reject=None):
        self.calls = []
        self.reject = reject

    async def chat(self, messages, **kw):
        tag = kw['tag']
        self.calls.append((tag,json.loads(messages[-1]['content'])))
        if tag == 'relation_propose':
            return dict(replace=0, outcomes=[dict(endpoint='recovery', aspect='direction',
                cards=['P1.F1','P2.F1'], coverage='missing', comparison='consistent',
                text='Both trials showed faster recovery with reverse filtration than control.')])
        return dict.fromkeys(kw['schema']['required'], 'unclear' if self.reject == tag else 'pass')


class TestContext(unittest.TestCase):
    def test_supported_descriptor_is_verified_then_delivered(self):
        data = fixture(); client = Check()
        asyncio.run(r.refine(data, client))
        self.assertEqual(data['relation_audit']['state'], 'accept')
        self.assertEqual(data['relation_audit']['context'], [{'Northfilter':'s3','Southfilter':'s3'}])
        self.assertEqual([tag for tag,_ in client.calls],['relation_propose','relation_local','relation_whole'])
        views = client.calls[1][1]['evidence']
        self.assertEqual(client.calls[2][1]['changed_evidence'][0]['evidence'], views)
        self.assertEqual([e['excerpt'] for e in views], [e['ref_excerpt'] for e in r.to_submission(data)['references']])
        self.assertTrue(all('reverse filtration' in e['excerpt'] for e in views))
        self.assertNotIn('Otherfilter',str(views))

    def test_no_partial_or_cross_paper_context(self):
        for k in ('review', 'wrong_arm', 'no_match', 'question_only', 'off'):
            d = fixture(); u = d['packets'][1]['units'][2]
            if k == 'review':
                u['section'] = 'Discussion'
            if k == 'wrong_arm':
                u['text'] = 'Northfilter uses reverse filtration.'
            if k == 'no_match':
                u['text'] = 'Southfilter is not described here.'
            if k == 'question_only':
                d['question'] = 'Do these trials agree on recovery?'
            if k == 'off':
                d['cfg']['relation_context'] = False
            client = Check('relation_local'); original = deepcopy(d['final']);asyncio.run(r.refine(d, client))
            self.assertEqual(original, d['final'])
            self.assertFalse(any(d['relation_audit'].get('context', [])))
            self.assertNotIn('uses reverse filtration', str(client.calls))
            self.assertEqual(d['relation_audit']['state'], 'reject_local')

    def test_retrieved_context_is_not_a_vote(self):
        for tag in ('relation_local', 'relation_whole'):
            d = fixture(); old = r.to_submission(d);client = Check(tag)
            asyncio.run(r.refine(d,client))
            self.assertEqual(old, r.to_submission(d))
            self.assertTrue(d['relation_audit']['context'][0])
            self.assertEqual(client.calls[-1][0],tag)

    def test_no_phrase_across_dose_or_units(self):
        for text in ('reverse 20 filtration', 'reverse ... filtration', 'reverse; filtration'):
            self.assertNotIn(('reverse','filtration'),r._context_pairs(text))
