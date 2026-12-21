from copy import deepcopy
import unittest

from medharness import benchmark_metrics as bm
from scripts.b1_paired import aggregate, interval, pair


def row(qid, hit, tp=0, fp=0, fn=0):
    counts = dict(covered=int(hit), matched=int(hit), unsupported=0, output=1, raw_output=1,
                  reference=1, neutralized=0, tp=tp, fp=fp, fn=fn)
    return dict(qid=qid,counts=counts,metrics=bm._metrics(counts),
                covered_by={'n1':[1]} if hit else {}, conflicts_by={'c1':1} if tp else {},
                status='answered',fallback=False)


class Paired(unittest.TestCase):
    def setUp(self):
        self.cat={q:dict(role='confirm',sourced=['n1'],cca=c,event_count=int(c=='positive')) for q,c in
                  [('yes','positive'),('no','negative'),('unk','unannotated')]}
        self.rows=[row('yes',True,1),row('no',True,fp=1),row('unk',False,fp=13)]

    def test_unannotated_not_negative(self):
        a=aggregate(self.rows,self.cat,'confirm')
        self.assertEqual(a['cca']['labelled'],2)
        self.assertEqual(a['cca']['events']['fp'],1)
        self.assertEqual(a['cca']['f1'],2/3)
        self.assertEqual(a['cca']['negatives_with_alarm'],1)
        self.assertEqual(a['macro']['gnf1'],2/3)
        self.assertEqual(a['cca']['macro_gnf1_on_labelled'],1)

    def test_no_intersection_or_drift(self):
        with self.assertRaises(ValueError):
            aggregate(self.rows[:-1],self.cat,'confirm')
        self.rows[0]['metrics']['gnf1']=.1
        with self.assertRaises(ValueError):
            aggregate(self.rows,self.cat,'confirm')

    def test_duplicate_credit(self):
        self.rows[0]['covered_by']['n1'].append(2)
        with self.assertRaises(ValueError):
            aggregate(self.rows,self.cat,'confirm')

    def test_interval_and_delta(self):
        self.assertEqual(interval({'a':1.,'b':1.}),[1.,1.])
        candidate=deepcopy(self.rows)
        candidate[-1]=row('unk',True)
        arms={'P':candidate,'O':self.rows}
        r=pair({k:{u['qid']:u for u in v}for k,v in arms.items()},
               {k:aggregate(v,self.cat,'confirm') for k,v in arms.items()}, 'P','O')
        self.assertEqual((r['totals']['gained'],r['totals']['lost'],r['totals']['retained']),(1,0,2))
        self.assertAlmostEqual(r['delta']['gnf1'],1/3)
        self.assertEqual(r['ci95'],[0.,1.])
