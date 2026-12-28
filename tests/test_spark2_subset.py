"""Source-governed subgroup candidate tests; all examples are fictitious."""
import asyncio
from copy import deepcopy
import unittest

from spark2 import scope
from spark2.pipeline import to_submission


KEEP = dict(action='keep',index=0,alternative=0,old='',new='',unit='')
BASE = 'In the sensor subset, we assessed whether the primary outcome of arrival delay differed between routes.'
OUT = 'The express route reduced the primary outcome of arrival delay by 8% versus control.'


def fixture(method=BASE, result=OUT, answer=None):
    text = answer or 'Within NORTH, the express route reduced the primary outcome of arrival delay by 8% versus control.'
    return dict(qid='example', question='What was the result concerning delay in NORTH?',
                cfg=dict(secondary_scope=True, subset_witness=True), plan={},
                final=[dict(text=text, cards=['a'])],
                cards=[dict(id='a', paper_key='pk', study=dict(label='NORTH secondary analysis'),
                            publication_types=['Secondary analysis'], evidence=['s2'], context=['s1'])],
                packets=[dict(key='pk', title='A study of NORTH', year=2020, authors=['Example'], pmid='123',
                              units=[dict(id='s1',text=method),dict(id='s2',text=result)])])


class Model:
    def __init__(self,reject):
        self.reject = reject
        self.calls = []

    async def chat(self,messages,**kw):
        tag = kw['tag']
        self.calls.append(tag)
        if tag == 'scope_propose':
            return deepcopy(KEEP)
        return dict.fromkeys(kw['schema']['required'],'unclear' if tag == self.reject else 'pass')


class TestSubset(unittest.TestCase):
    def check(self,tr,state,reject=None):
        before = to_submission(tr);model = Model(reject)
        asyncio.run(scope.refine(tr,model));after = to_submission(tr)
        self.assertEqual(state,tr['scope_audit']['state'])
        if state != 'accept':
            self.assertEqual(before,after)
        else:
            self.assertEqual(before['references'],after['references'])
            self.assertIn('Within NORTH (sensor subset),',after['response_str'])
        return model.calls

    def test_qualifier_keeps_original_evidence(self):
        self.assertEqual(self.check(fixture(),'accept'), ['scope_propose','scope_local','scope_whole'])

    def test_vetoes(self):
        self.check(fixture(),'reject_local','scope_local')
        self.check(fixture(),'reject_whole','scope_whole')

    def test_ambiguous_or_other_endpoint(self):
        tr = fixture();tr['cards'][0]['context'].append('s3')
        tr['packets'][0]['units'].append(dict(id='s3',text=BASE.replace('sensor','outdoor')))
        self.check(tr,'keep')
        self.check(fixture('In the sensor subset, we studied seasonal temperatures.'),'keep')
        self.check(fixture('In the sensor subset, 8% of people had an arrival delay.'),'keep')
        self.check(fixture(answer='Within NORTH, in the sensor subset the primary outcome was reduced by 8%.'),'keep')

    def test_off_and_unlinked(self):
        tr=fixture();tr['cfg'].pop('subset_witness');self.check(tr,'keep')
        tr=fixture();tr['cards'][0]['context']=[];self.check(tr,'keep')
