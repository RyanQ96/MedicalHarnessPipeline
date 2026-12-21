import unittest
from copy import deepcopy
from scripts.b1_same_witness import compare, local


def view(sentences=('A','B'),credit=(1,),number=7,excerpt='text'):
    payload=dict(sentences=[dict(sentence=i,text=t,refs=[number]) for i,t in enumerate(sentences,1)],
                 excerpts=[dict(ref=number,text=excerpt)])
    vote=dict(claims=[dict(id=i,text=t,duplicate_of=0,supported=True,sentence=i)for i,t in enumerate(sentences,1)])
    row=dict(neutral=[],covered_by={'x':list(credit)} if credit else {},
             counts=dict(raw_output=len(sentences),neutralized=0,matched=len(credit),unsupported=0))
    return local(payload,vote,row)


class SameWitness(unittest.TestCase):
    def test_different_context_same_local_read(self):
        a=view();b=view(('A','C'),(),number=43)
        b['inventory'][1]=[('A vs treatment',True,False)]
        old=deepcopy(b)
        diff=compare(a,b)
        self.assertEqual(diff['shared'],1)
        self.assertEqual(diff['left_only_same_witness'],{'x':[(1,1)]})
        self.assertEqual(len(diff['different_inventory']),1)
        self.assertEqual(compare(b,a)['right_only_same_witness'],{'x':[(1,1)]})
        self.assertEqual(b,old)

    def test_changed_excerpt_no_flag(self):
        diff=compare(view(),view(credit=(),excerpt='revised'))
        self.assertEqual(diff['shared'],0)
        self.assertFalse(diff['left_only_same_witness'])

    def test_multisentence_partial_not_same(self):
        diff=compare(view(credit=(1,2)),view(('A','C'),()))
        self.assertEqual(diff['shared'],1)
        self.assertFalse(diff['left_only_same_witness'])

    def test_no_credit_flip_when_moved(self):
        diff=compare(view(),view(('B','A'),(2,)))
        self.assertEqual(diff['shared'],2)
        self.assertFalse(diff['left_only_same_witness'] or diff['right_only_same_witness'])

    def test_repeat_and_empty(self):
        self.assertEqual(compare(view(('A','A','A')),view(('A','A')))['shared'],2)
        self.assertEqual(compare(view(),view((),()))['shared'],0)
