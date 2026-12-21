import unittest
from copy import deepcopy
from scripts.r1_transfer import extract


class TestTransfer(unittest.TestCase):
    def setUp(self):
        self.docs={'a':dict(title='Paper one.',authors=['L'],year=2048,pmid='1',abstract='do not show this')}
        self.a=dict(response_str='Only this [7].\nReferences\n[7] L. Paper one. 2048. PMID: 1.',
                    references=[dict(record_id='PMID: 1',reference_id='7')],
                    sentences=[dict(sentence1=dict(text='Only this.',supported_citations=['7']))])

    def test_verified_projection(self):
        self.assertEqual(extract(self.a,self.docs),{'7':dict(title='Paper one',year=2048)})

    def test_bound_wrong_article(self):
        for old,new in [('PMID: 1','PMID: 2'),('2048','2099'),('Paper one','Paper two'),('Only this','Other text'),('[7] L','[9] L'),('\nReferences','\nSomething')]:
            bad=dict(self.a,response_str=self.a['response_str'].replace(old,new))
            with self.assertRaises(ValueError):extract(bad,self.docs)

    def test_ambiguous_and_hidden(self):
        with self.assertRaises(ValueError):extract(self.a,dict(self.docs,b=deepcopy(self.docs['a'])))
        with self.assertRaises(ValueError):extract(dict(self.a,response_str='Only this [7].'),self.docs)
        with self.assertRaises(ValueError):extract(dict(self.a,response_str=self.a['response_str']+'\n[2] Other.'),self.docs)
