import asyncio
from copy import deepcopy
import unittest

from spark2 import relations as r


def case():
    data = dict(qid='unknown', question='Did the studies agree on recovery?',
                plan={}, export={}, cards=[], packets=[], final=[])
    for i, name in enumerate(['East', 'West', 'Decoy'], 1):
        claim = f'In {name} the recovery rate was {i+40}% versus 30% with control.'
        data['cards'].append(dict(id=f'P{i}.F1', paper_key=name, claim=claim, study={'label': name},
                                  evidence=['S1'], context=[], title=name))
        data['packets'].append(dict(key=name, title=name, year=2010, authors=['Example A'], pmid=str(i),
                                     units=[dict(id='S1', text=claim), dict(id='S2', text='Uncited material')]))
        if i < 3:
            data['final'].append(dict(text=claim, cards=[f'P{i}.F1']))
    return data


class Client:
    def __init__(self, steps):
        self.calls = []
        self.steps = list(steps)

    async def chat(self, messages, **kwargs):
        self.calls.append((messages[1]['content'], kwargs))
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step


def proposal(at=0, ids=('P1.F1','P2.F1'), text='Both studies favored active treatment for recovery.'):
    return dict(replace=at, outcomes=[dict(endpoint='recovery', aspect='direction', comparison='consistent',
                                          coverage='misdirected' if at else 'missing', text=text, cards=list(ids))])


class TestRelations(unittest.TestCase):
    local = dict.fromkeys(r.LOCAL_AXES, 'pass')
    whole = dict.fromkeys(r.WHOLE_AXES, 'pass')

    def probe(self, steps):
        data = case()
        client = Client(steps)
        asyncio.run(r.refine(data, client))
        self.assertNotIn('Decoy', str(client.calls))
        self.assertNotIn('Uncited material', str(client.calls))
        self.assertTrue(all(k['retries'] == 1 for _, k in client.calls))
        if data['relation_audit']['state'] != 'accept':
            self.assertEqual(case()['final'], data['final'])
        return data, client

    def test_both_verifications(self):
        data, client = self.probe([proposal(), self.local, self.whole])
        self.assertEqual(data['relation_audit']['state'], 'accept')
        self.assertEqual(data['final'][:-1], case()['final'])
        self.assertEqual(r.to_submission(data)['sentences'][-1]['sentence3']['supported_citations'], ['1', '2'])
        self.assertEqual(len(client.calls), 3)

    def test_negative_votes_and_errors(self):
        for steps in ([proposal(), {}], [proposal(), dict(self.local, scope='unclear')],
                      [proposal(), self.local, dict(self.whole, preservation='fail')],
                      [proposal(), self.local, RuntimeError('no response')]):
            data, _ = self.probe(steps)
            self.assertNotEqual(data['relation_audit']['state'], 'accept')

    def test_structural_gate(self):
        for p in [proposal(1), proposal(-1), proposal(4), proposal(ids=['P1.F1','P3.F1']),
                  proposal(ids=['P1.F1','P1.F1']), proposal(text='Recovery was 81%.'),
                  proposal(text=case()['final'][0]['text'])]:
            data, client = self.probe([p])
            self.assertEqual(data['relation_audit']['state'], 'reject_structure')
            self.assertEqual(len(client.calls), 1)

    def test_two_sentences_one_unsafe_rolls_back(self):
        p = proposal()
        p['outcomes'].append(dict(p['outcomes'][0], endpoint='toxicity', text='There was no effect on toxicity.'))
        data, client = self.probe([p, self.local, dict(self.local, outcomes='fail')])
        self.assertEqual(data['relation_audit']['state'], 'reject_local')
        self.assertEqual(len(client.calls), 3)

    def test_safe_append_only_missing_outcome(self):
        p = proposal()
        p['outcomes'].append(dict(p['outcomes'][0], endpoint='death', coverage='insufficient', text=''))
        data, client = self.probe([p, self.local, self.whole])
        self.assertEqual(data['relation_audit']['state'], 'accept')
        self.assertEqual(len(client.calls), 3)

    def test_deny_unsupported_edits(self):
        for p in [dict(proposal(), replace=1), proposal(text='Both agreed [P2.F1].'),
                  proposal(text='Both agreed [1].'), proposal(text='From P1.F1 and P2.F1, both agreed.')]:
            data, _ = self.probe([p])
            self.assertEqual(data['relation_audit']['state'], 'reject_structure')

    def test_preserve_original_units(self):
        data = case()
        old = dict(data['cards'][0], id='P1.F2', evidence=['S2'])
        data['cards'].append(old)
        data['final'].append(dict(text='Rates varied across the studies.', cards=['P1.F2','P2.F1']))
        frozen = deepcopy(data['final'])
        client = Client([proposal(at=3)])
        asyncio.run(r.refine(data, client))
        self.assertEqual(data['relation_audit']['error'], 'would_lose_witness')
        self.assertEqual(data['final'], frozen)
        self.assertEqual(len(client.calls), 1)

    def test_no_content_requests(self):
        p = proposal(text='')
        p['outcomes'][0]['coverage'] = 'covered'
        data, _ = self.probe([p])
        self.assertEqual(data['relation_audit']['state'], 'keep')
        data = case();data['question'] = 'What were the rates?'
        client = Client([])
        asyncio.run(r.refine(data, client))
        self.assertEqual(client.calls, [])
