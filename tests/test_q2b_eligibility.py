import unittest
from copy import deepcopy
from test_q1_readers import row
from scripts.q2b_eligibility import verify_labels, prior
from scripts.q2_oracle_audit import project


def fixture():
    a=row();a['conflicts']=[dict(id='e',text='They disagreed.')]
    k=dict(claims=[dict(id=i,sentence=1,text=str(i),root=i,supported=True,strict_supported=True)for i in range(1,5)],groups={'a':[[1,2]]},events=[dict(claim=4,match='e')]);t=dict(claims=4,matched=2,unsupported=0,covered=['a'],semantic=['a'],conflicts=['e'],false_events=0)
    a['truth']=dict(t,strict_excerpt=deepcopy(t),reason='mechanical control')
    return a,k


class Integrity(unittest.TestCase):
    def test_multi_claim_target_and_true_background(self):
        r,k=fixture();v=verify_labels(r,k)['full_submission'];self.assertEqual(v['credited'],[1,2]);self.assertEqual(v['supported_nonmatching'],[3,4])

    def test_all_supported_is_not_matched(self):
        r,k=fixture();r['truth']['matched']=4
        with self.assertRaisesRegex(ValueError,'ledger'):verify_labels(r,k)

    def test_occurrence_repeat(self):
        r,k=fixture();k['claims'][0]['supported']=k['claims'][0]['strict_supported']=False;k['claims'][2]['root']=1
        r['truth']['unsupported']=r['truth']['strict_excerpt']['unsupported']=1
        self.assertEqual(verify_labels(r,k)['full_submission']['credited'],[1,2])

    def test_shortest_choice(self):
        r,k=fixture();k['groups']['a']=[[2],[1]];r['truth']['matched']=r['truth']['strict_excerpt']['matched']=1
        self.assertEqual(verify_labels(r,k)['full_submission']['credited'],[1])

    def test_no_unsupported_reference(self):
        r,k=fixture();k['claims'][1]['strict_supported']=False
        with self.assertRaisesRegex(ValueError,'ledger'):verify_labels(r,k)
        r['truth']['strict_excerpt'].update(matched=0,covered=[],unsupported=1)
        self.assertEqual(verify_labels(r,k)['strict_excerpt']['credited'],[])

    def test_redundant_and_missing_groups(self):
        for groups in [{},{'a':[[1],[1,2]]},{'a':[[1,1]]},{'a':[[5]]}]:
            r,k=fixture();k['groups']=groups
            with self.assertRaises(ValueError):verify_labels(r,k)

    def test_definition_incident(self):
        d=project(['1:A','2:B','3:C','12:X','23:Y']);self.assertEqual((d['facts'],d['key_numerator'],d['events']),(3,5,2))
        d=project(['1:b','3:h','2:C']);self.assertEqual((d['facts'],d['key_numerator'],d['other']),(1,3,2))
