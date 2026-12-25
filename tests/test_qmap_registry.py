"""Offline, invented warehouse data only. The registry line is context, never a verdict."""
import copy
import unittest
from unittest.mock import patch
from medharness import study_binding as sb


class RegistrationTest(unittest.TestCase):
    trial = '(Supported by Warehouse Partners; ORBIT 41 Study ClinicalTrials.gov number, NCT00000011 .).'

    def lines(self, last=None, title='Rack labels'):
        return [dict(id='s#'+str(i), key='s', view='abstract' if i else 'title', text=t)
                for i,t in enumerate((title, 'Blue had 12 items and red had 9 items.', last or self.trial))]

    def proposed(self, **kw):
        return dict(findings=[dict(text='In the ORBIT 41 trial, blue had 12 items.', result=[2], context=[])], **kw)

    def test_new_name_is_verbatim_non_mutating_and_not_a_result(self):
        lines=self.lines();node=sb.graph(lines,self.proposed());before=copy.deepcopy(node)
        m=sb._registration_hint(lines,node)
        self.assertEqual(before,node);self.assertEqual(m['name'],'ORBIT 41')
        self.assertEqual(m['edges']['identity'],['s#2']);self.assertEqual(m['findings'],node['findings'])
        results,ctx,flags=sb.witness(m,m['findings'][0],{x['id']:x for x in lines})
        self.assertEqual(results,[lines[1]]);self.assertEqual(ctx,[lines[2]]);self.assertEqual(flags,[])
        with patch.object(sb,'ask',return_value=({'supported':False},None,None))as verify:
            verdict=sb.check(None,m,m['findings'][0],{x['id']:x for x in lines},'x')
            self.assertFalse(verdict['accepted']);verify.assert_called_once()
        self.assertIs(sb._registration_hint(lines,m),m)

    def test_opting_out_or_decode_error_never_populates_a_label(self):
        lines=self.lines()
        for q,err,expect in [(None,None,''),('What about an invented label?',None,'ORBIT 41'),('What about another name?','error','')]:
            with patch.object(sb,'ask',return_value=(self.proposed(),None,err)):
                self.assertEqual(sb.map_report(None,lines,question=q)['name'],expect)

    def test_denies_ambiguous_or_unattested_names(self):
        values=(self.trial.replace('ORBIT 41 Study ',''),self.trial.replace('ORBIT 41','ORBIT 41 and JET'),
                self.trial.replace('Warehouse Partners','A previous trial'),self.trial.replace('ORBIT 41','NCT00000020'),
                self.trial.replace('ORBIT 41','Trial'), 'Background: '+self.trial,self.trial+' NCT00000011',
                self.trial+' NCT00000012',self.trial.replace('ORBIT 41 Study','ORBIT 41 vs ORBIT 42'))
        for last in values:
            with self.subTest(last=last):
                lines=self.lines(last);node=sb.graph(lines,self.proposed());self.assertIs(sb._registration_hint(lines,node),node)
        for title in ('ORBIT 42 trial results','Pooled comparison','Systematic review of shelves','Two trials'):
            lines=self.lines(title=title);node=sb.graph(lines,self.proposed());self.assertIs(sb._registration_hint(lines,node),node)

    def test_do_not_override_existing_label_or_use_registration_as_result(self):
        lines=self.lines();node=sb.graph(lines,self.proposed(name='Rack labels',identity=1));self.assertIs(sb._registration_hint(lines,node),node)
        o=self.proposed();o['findings'][0]['result']=[3];node=sb.graph(lines,o);self.assertIs(sb._registration_hint(lines,node),node)
        o=self.proposed();o['findings'][0]['context']=[3];node=sb.graph(lines,o);m=sb._registration_hint(lines,node)
        self.assertEqual(m['findings'][0]['bindings']['identity'],['s#2']);self.assertNotIn('identity',node['findings'][0]['bindings'])

    def test_other_name_does_not_borrow_context(self):
        lines=self.lines();o=self.proposed();o['findings'][0]['text']='In the MOON 41 trial, blue had 12 items.'
        node=sb._registration_hint(lines,sb.graph(lines,o));_,c,flags=sb.witness(node,node['findings'][0],{x['id']:x for x in lines})
        self.assertFalse(c);self.assertIn('unanchored_study',flags)

    def test_never_borrow_a_prefix(self):
        for label in ('ORBIT 410', 'ORBIT 41-B', 'HIGHORBIT 41', 'ORBIT 41 II'):
            lines=self.lines();o=self.proposed();o['findings'][0]['text']=f'In the {label} trial, blue had 12 items.'
            node=sb.graph(lines,o);self.assertIs(sb._registration_hint(lines,node),node)

    def test_non_numeric_label_no_sponsor(self):
        lines=self.lines('(ORBIT ClinicalTrials.gov identifier: NCT00000011.)');m=sb._registration_hint(lines,sb.graph(lines,{}));self.assertEqual(m['name'],'ORBIT')


if __name__=='__main__':unittest.main()
