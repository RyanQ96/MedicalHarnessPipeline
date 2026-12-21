from copy import deepcopy
import unittest
from scripts.b1_replay_guard import subset,usage,check_controls


class Guard(unittest.TestCase):
    def setUp(self):
        self.base=['1.shared.write','1.B2.complete','1.B2.local','1.B2.whole','1.B0.local','1.B0.whole']
        self.new=['1.P.complete','1.P.local','1.P.whole']
        self.rec=dict(order=self.base+self.new, fresh=list(self.new), calls={s:dict(start='a',request='b',response='c')for s in self.base+self.new})

    def test_reused_charged_once(self):
        self.assertEqual(subset(self.rec,1,True),set(self.new))
        with self.assertRaises(ValueError):subset(self.rec,1,False)
        self.rec['fresh']+=self.base
        with self.assertRaises(ValueError):subset(self.rec,1,True)
        self.assertEqual(len(subset(self.rec,1,False)),9)

    def test_unknown_calls(self):
        self.rec['order'].append('1.P.write')
        self.rec['calls']['1.P.write']={}
        with self.assertRaises(ValueError):subset(self.rec,1,True)

    def test_duplicate_fresh(self):
        self.rec['fresh'].append(self.new[0])
        with self.assertRaises(ValueError):subset(self.rec,1,True)

    def test_no_matching_old_P_requirement(self):
        other=deepcopy(self.rec)
        other['calls']['1.P.complete']['response']='new'
        controls={arm:([],[]) for arm in ('B0','B2')}
        check_controls(1,self.rec,other,controls)
        other['calls']['1.shared.write']['response']='reroll'
        with self.assertRaises(ValueError):check_controls(1,self.rec,other,controls)

    def test_errors_count(self):
        a=usage([dict(error=None,prompt=21,completion=7),dict(error='context_limit',prompt=None,completion=None)],222)
        self.assertEqual(a,dict(attempts=2,dispatch_attempts=1,reserved=222,prompt=21,completion=7,unknown_usage=1,errors=1,context_skips=1))
