import unittest
from copy import deepcopy
from scripts import r1_audit as r
from scripts import q1_readers as q
from test_q1_readers import row, simulated


class RepeatAudit(unittest.TestCase):
    def test_full_and_strict(self):
        a=row();k,data=q.views(a);job=q.make('direct',k,data);v=q.ballot.convert(job,simulated(job))['judgment'];out=r.full(a,v,v)
        self.assertEqual(out['strict']['gnf1'],0);self.assertEqual(out['metrics']['gnf1'],1)
        self.assertTrue(v['first']['claims'][0]['supported'])

    def test_flip_without_denominator_drift(self):
        a=row();k,data=q.views(a);job=q.make('direct',k,data);v=q.ballot.convert(job,simulated(job))['judgment'];out=r.full(a,v,v)
        other=deepcopy(v);other['second']['facts'][0]['groups']=[];out2=r.full(a,other,other)
        score=r.compare_reads({'x':a},{'x':dict(qid='mock',arm='O')},[{'x':out},{'x':out2}]);self.assertEqual((score['mae'],score['flips'],score['cells'],score['agreement']),(1,1,1,0))

    def test_unsupported_same_match(self):
        a=row();k,data=q.views(a);job=q.make('direct',k,data);v=q.ballot.convert(job,simulated(job))['judgment'];out=r.full(a,v,v)
        v['first']['claims'][0].update(supported=False,evidence=[]);v['metadata']=[];out2=r.full(a,v,v)
        score=r.compare_reads({'x':a},{'x':dict(qid='mock',arm='B0')},[{'x':out},{'x':out2}]);self.assertEqual(score['semantic_flips'],0);self.assertEqual(score['flips'],1);self.assertEqual(score['strict_mae'],0)

    def test_semantic_overcompletion_can_be_hidden_by_support_veto(self):
        a=row();a['nuggets'][0]['id']='n1';k,data=q.views(a);job=q.make('direct',k,data);v=q.ballot.convert(job,simulated(job))['judgment']
        v['first']['claims'][0].update(text='An extra arm: placebo',supported=False,evidence=[]);v['metadata']=[];out=r.full(a,v,v)
        score=r.compare_reads({'x':a},{'x':dict(qid='W16_EXT_03',arm='P')},[{'x':out},{'x':out}]);self.assertEqual(score['agreement'],1);self.assertEqual(len(score['sentinels']),2);self.assertEqual(score['sentinels'][0]['inserted'],[1])
