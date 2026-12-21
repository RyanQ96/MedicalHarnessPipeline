import unittest
from fractions import Fraction
from scripts import q2b_close as c


def ledger(groups, good, roots=None):
    if not roots:
        roots = range(1,len(good)+1)
    return dict(groups=groups, claims=[dict(id=i,root=root,supported=ok) for i,(root,ok) in enumerate(zip(roots,good,strict=True),1)])


class CountingAudit(unittest.TestCase):
    def test_zero_and_denominator(self):
        self.assertEqual(c.f1(0,1,0,2),0)
        self.assertEqual(c.f1(2,4,2,3),Fraction(4,7))
        self.assertEqual(c.f1(4,5,3,3),Fraction(8,9))

    def test_fixed_coverage_variable_union(self):
        data = ledger({'a':[[1,3],[2,3]],'b':[[1,4]],'c':[[5]]},[True]*5)
        result = c.sensitivity(data,'supported')
        self.assertEqual(result['root_orders'],{'4/5 → 8/9':60,'5/5 → 1':60})
        self.assertEqual(result['hits'],['a','b','c'])
        self.assertEqual(result['support_deletions'][1]['effect'],'tie')
        self.assertEqual(result['support_deletions'][0]['lost'],['b'])

    def test_canonical_repeat_not_double_credit(self):
        data = ledger({'a':[[1]],'b':[[2]]},[False,True,True], [1,2,1])
        result = c.sensitivity(data,'supported')
        self.assertEqual(result['root_orders'],{'2/3 → 4/5':2})
        self.assertEqual(result['support_deletions'][1]['lost'],['a'])

    def test_independent_group_no_change(self):
        data = ledger({'a':[[1],[2]],'b':[[3]]},[True]*3)
        self.assertEqual(c.sensitivity(data,'supported')['root_orders'],{'2/3 → 4/5':6})

    def test_support_loss_can_raise_precision_in_general(self):
        # Abstract counterexample, NOT a new board, benchmark result or reader observation.
        # One joint result supplies both targets, or two individual results can do so.
        data = ledger({'a':[[1],[2]],'b':[[1],[3]]},[True]*3)
        result = c.sensitivity(data,'supported')
        self.assertEqual(result['support_deletions'][0]['lost'],[])
        self.assertEqual(result['support_deletions'][0]['effect'],'increase')
        self.assertEqual(result['base'],'1/2')
        self.assertEqual(result['support_deletions'][0]['f1'],'4/5')

    def test_no_credit_without_complete_group(self):
        data = ledger({'a':[[1,2]],'b':[]},[False,True])
        check = c.sensitivity(data,'supported')
        self.assertEqual(check['hits'],[])
        self.assertEqual(check['root_orders'],{'0/2 → 0':2})

    def test_bad_duplicate_id_order(self):
        with self.assertRaises(ValueError):
            c.count(ledger({'a':[[1]]},[True,True]),(1,1),{1,2})
