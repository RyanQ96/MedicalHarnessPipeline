import unittest
from fractions import Fraction
from itertools import permutations

from scripts import e05_counter_properties as props


class CountingContract(unittest.TestCase):
    def test_antichains_including_no_match(self):
        for n,expected in enumerate((2,5,19),1):
            options=list(props.families(n))
            self.assertEqual(len(set(options)),expected)
            self.assertIn((),options)
            self.assertNotIn((0,),options)
            self.assertTrue(all(set(f)<=set(range(1,1<<n)) for f in options))
        self.assertNotIn((1,3),set(props.families(2)))
        self.assertIn((1,6),set(props.families(3)))

    def test_no_tie_or_permutation_can_stop_the_gain(self):
        # One target. Unit A on its own is sufficient, as are B and C together.
        graph=((0b001,0b110),)
        for order in permutations((1,2,3)):
            pre,hits=props.measured(graph,0b111,order)
            post,still=props.measured(graph,0b110,order)
            self.assertEqual(hits,still)
            self.assertEqual(hits,{0})
            self.assertEqual((pre,post),(Fraction(1,2),Fraction(4,5)))
            self.assertEqual(props.envelope(3,graph,0b111),(pre,pre,True))
            self.assertEqual(props.envelope(3,graph,0b110),(post,post,True))

    def test_envelope_is_not_the_set_of_relabelings(self):
        # Two identical families must choose the same earliest ID in any consistent ordering.
        graph=((1,2),(1,2))
        values={props.measured(graph,3,o)[0] for o in permutations((1,2))}
        self.assertEqual(values,{Fraction(2,3)})
        self.assertEqual(props.envelope(2,graph,3),(Fraction(2,3),Fraction(1),False))

    def test_disjoint_targets_no_instability(self):
        graph=((1,),(2,))
        for good in range(4):
            values={props.measured(graph,good,o)[0] for o in permutations((1,2))}
            self.assertEqual(values,{Fraction(good.bit_count(),2)})

    def test_two_units_can_change_precision_at_fixed_recall(self):
        graph=((1,2),(1,))
        self.assertEqual(props.measured(graph,3,(1,2)),(Fraction(2,3),{0,1}))
        self.assertEqual(props.measured(graph,3,(2,1)),(Fraction(1),{0,1}))

    def test_finite_domain_and_boundaries(self):
        with self.assertRaises(ValueError):list(props.families(4))
        with self.assertRaises(ValueError):props.grid(3,3)
        with self.assertRaises(ValueError):props.measured(((1,),),1,(1,1))
        result=props.run();t=result['totals']
        self.assertEqual(t['graphs'],sum(k+k*k for k in (2,5,19)))
        self.assertEqual((t['states'],t['computations'],t['support_edges']),(3172,18492,4686))
        self.assertEqual((t['loss'],t['tie'],t['gain']),(2700,1956,30))
        self.assertEqual(t['coverage_gain'],0)
        self.assertEqual((t['id_sensitive'],t['local_choice_sensitive']),(220,261))
        self.assertEqual(t['unique_forced_gain'],t['forced_gain'])
        self.assertEqual(t['forced_gain'],18)
        self.assertEqual(result['by_units_x_targets']['3x1']['forced_gain'],3)
