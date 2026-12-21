import unittest
from scripts import q2b_transfer as t


class TransferGate(unittest.TestCase):
    def setUp(self):
        self.row=dict(delta={'gnf1':0},sets={'covered':{'added':[],'lost':[]}})
        self.j=dict(gates={'repeat_1':True,'repeat_2':True},numeric_candidate=True,repetitions=[dict(gates={'no_reversal':True},rows={'a':self.row,'b':dict(delta={'gnf1':.01},sets={})})for i in range(2)])
        self.s=dict(study=t.STUDY,report={'full_submission':{'J3':self.j}},flags={'J3':[{},{}]})

    def test_reject_repurposed_study(self):
        self.s['study']='different'
        with self.assertRaises(ValueError):t.required(self.s)

    def test_reject_either_repeat(self):
        for i in range(2):
            self.j['repetitions'][i]['gates']['no_reversal']=False
            with self.assertRaises(ValueError):t.required(self.s)
            self.j['repetitions'][i]['gates']['no_reversal']=True

    def test_reject_invalid_unit(self):
        self.s['flags']['J3'][1]['a']={'invalid':[2]}
        with self.assertRaises(ValueError):t.required(self.s)

    def test_audit_flags_and_changes(self):
        self.assertEqual(t.required(self.s),{'b'})
        self.s['flags']['J3'][1]['a']={'invalid':[],'joint':['inspect']}
        self.assertEqual(t.required(self.s),{'a','b'})
        self.s['flags']['J3'][1]={};self.row['sets']['covered']['lost']=['n2']
        self.assertEqual(t.required(self.s),{'a','b'})
