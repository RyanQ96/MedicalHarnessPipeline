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


def binding(at=0, ids=('P1.F1','P2.F1'), text='Both studies favored active treatment for recovery.'):
    return dict(replace=at, sentences=[dict(text=text, cards=list(ids))])


def plan(**kwargs):
    row = dict(endpoint='recovery', cards=['P1.F1','P2.F1'], comparison='consistent',
               aspect='direction', coverage='missing', text='')
    return dict(replace=0, outcomes=[dict(row, **kwargs)])


class TestRelations(unittest.TestCase):
    local = dict.fromkeys(r.LOCAL_AXES, 'pass')
    whole = dict.fromkeys(r.WHOLE_AXES, 'pass')

    def probe(self, steps, data=None):
        if data is None:
            data = case()
        original = deepcopy(data['final'])
        client = Client(steps)
        asyncio.run(r.refine(data, client))
        self.assertNotIn('Decoy', str(client.calls))
        if not any(s.get('extra_units') for s in original):
            self.assertNotIn('Uncited material', str(client.calls))
        self.assertTrue(all(k['retries'] == 1 for _, k in client.calls))
        if data['relation_audit']['state'] != 'accept':
            self.assertEqual(original, data['final'])
        return data, [v['tag'] for _, v in client.calls]

    def test_both_verifications(self):
        text = binding()['sentences'][0]['text']
        for p in (plan(text=text), plan(text=text, comparison='incomparable')):
            data, tags = self.probe([p, self.local, self.whole])
            self.assertEqual(data['relation_audit']['state'], 'accept')
            self.assertEqual(data['final'][:-1], case()['final'])
            self.assertEqual(r.to_submission(data)['sentences'][-1]['sentence3']['supported_citations'], ['1', '2'])
            self.assertEqual(tags, ['relation_propose','relation_local','relation_whole'])
        data, tags = self.probe([plan(coverage='covered'), dict(text=text), self.local, self.whole])
        self.assertEqual(tags, ['relation_propose','relation_bind','relation_local','relation_whole'])
        self.assertEqual(data['relation_audit']['state'], 'accept')

    def test_negative_votes_and_errors(self):
        for tail in ([{}], [dict(self.local, scope='unclear')],
                     [self.local, dict(self.whole, preservation='fail')],
                     [self.local, RuntimeError('no response')]):
            data, _ = self.probe([plan(text='The studies agreed.'), *tail])
            self.assertNotEqual(data['relation_audit']['state'], 'accept')

    def test_structural_gate(self):
        data = case()
        for b in [binding(1), binding(-1), binding(4), binding(ids=['P1.F1','P3.F1']),
                  binding(ids=['P1.F1','P1.F1']), binding(text='Recovery was 81%.'),
                  binding(text=case()['final'][0]['text']), binding(text='Both agreed [P2.F1].'),
                  binding(text='Both agreed [1].'), binding(text='From P1.F1 and P2.F1, both agreed.'),
                  binding(text='Not finished'), binding(text='A sentence. Another.'),
                  binding(text='The estimates (95% CI.')]:
            with self.assertRaises(ValueError):
                r.apply_proposal(data['final'], b, {x['id']:x for x in data['cards']})

    def test_two_sentences_one_unsafe_rolls_back(self):
        p = plan(text='The studies agreed.')
        p['outcomes'].append(dict(p['outcomes'][0], text='There was no effect on toxicity.', endpoint='toxicity'))
        data, tags = self.probe([p, self.local, dict(self.local, outcomes='fail')])
        self.assertEqual(data['relation_audit']['state'], 'reject_local')
        self.assertEqual(tags[-2:], ['relation_local']*2)

    def test_safe_append_only_missing_outcome(self):
        p = plan(text='Both trials showed improved recovery.')
        p['outcomes'].append(dict(p['outcomes'][0], endpoint='death', cards=['P1.F1']))
        data, _ = self.probe([p, self.local, self.whole])
        self.assertEqual(data['relation_audit']['state'], 'accept')
        self.assertEqual([i['endpoint']for i in data['relation_audit']['gaps']], ['recovery'])

    def test_preserve_original_units(self):
        data = case()
        recap = dict(text='The rates differed.', cards=['P1.F1','P2.F1'], extra_units={'East':['S2']})
        data['final'].append(recap)
        p = plan(text='Both studies favored active treatment for recovery.')
        p['replace'] = 1
        data, tags = self.probe([p, self.local, self.whole], data)
        self.assertEqual(data['relation_audit']['binding']['replace'], 3)
        self.assertEqual(data['final'][:2], case()['final'])
        self.assertEqual(data['final'][-1]['extra_units'], {'East':['S2']})

    def test_no_content_requests(self):
        data = case()
        data['final'].extend(binding()['sentences'])
        data, tags = self.probe([plan(coverage='covered')], data)
        self.assertEqual(tags, ['relation_propose'])
        self.assertEqual(data['relation_audit']['state'], 'keep')
        data = case();data['question'] = 'What were the rates?'
        client = Client([])
        asyncio.run(r.refine(data, client))
        self.assertEqual(client.calls, [])

    def test_no_edited_answer_without_witness(self):
        for p in [plan(coverage='insufficient'), plan(cards=['P1.F1'])]:
            data, tags = self.probe([p])
            self.assertEqual(tags, ['relation_propose'])
            self.assertEqual(data['relation_audit']['state'], 'keep')
        data, _ = self.probe([plan(), dict(replace=0, sentences=[])])
        self.assertEqual(data['relation_audit']['state'], 'no_binding')
