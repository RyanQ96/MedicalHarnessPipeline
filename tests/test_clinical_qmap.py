"""Question conditioning contract: fictional rows, no model or network access."""
import copy
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from medharness import scope_synthesis as scope, study_binding as sb


class QuestionMapTest(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(key='p', id=f'p#a{k}', view='abstract', text=t) for k,t in enumerate((
            'Cobalt compared the blue and red shelves.', 'The counts at noon were 12 and 9.'
        ))]
        self.read = dict(stage='report_read', key='p', sources=[s['id'] for s in self.lines])
        self.s = NS(question='Was the count 77 at night in “Ruby”?', spans={s['id']:s for s in self.lines},
                    events=[self.read], docs={'p':{'title':'Shelves'}}, answer=[{'secret':'not sent'}])
        self.h = NS(llm=Mock(),cfg={'study_binding':{'workers':3,'checks':16},'verifier':{}})
        self.h.llm.chat.return_value=({'findings':[]}, {}, None)

    def test_default_exact_order(self):
        with patch.object(sb,'ask',return_value=({},None,None)) as a:
            sb.map_report(self.h.llm,self.lines)
            sb.map_for_question(self.h,self.s,self.lines)
            self.h.cfg['study_binding']['question_conditioned']=False
            sb.map_for_question(self.h,self.s,self.lines)
            self.assertEqual(a.call_args_list,[a.call_args]*3)
            self.assertIs(a.call_args.args[1],sb._MAP)
            self.assertEqual(a.call_args.args[2],{'lines':{1:self.lines[0]['text'],2:self.lines[1]['text']}})

    def test_both_routes_only_literal_question(self):
        for enabled in (False,True):
            h,s=self.h,copy.deepcopy(self.s)
            h.cfg['study_binding']['question_conditioned']=enabled
            with patch.object(sb,'ask',return_value=({'findings':[]},None,None))as a,patch.object(sb,'LLM'),patch.object(sb,'combine'),patch.object(scope.report_reader,'read',return_value={'p':(self.lines,[self.read])}):
                sb.bind(h,s)
                s.events=[]
                scope._read_extra(h,s,['p'])
                self.assertEqual(a.call_count,2)
                self.assertEqual(a.call_args_list[0],a.call_args_list[1])
                _,sys,payload,schema,budget=a.call_args.args
                self.assertEqual(sys,sb._QUESTION_MAP if enabled else sb._MAP)
                self.assertIs(schema,sb._SCHEMA)
                self.assertEqual(budget,2000)
                self.assertEqual(list(payload),['question','lines'] if enabled else ['lines'])
                if enabled:self.assertEqual(payload['question'],s.question)
                self.assertEqual(payload['lines'],{1:self.lines[0]['text'],2:self.lines[1]['text']})
                self.assertNotIn('secret',json.dumps(payload))
                self.assertEqual(s.events[-1]['findings'],[])

    def test_question_does_not_authorize_anchors(self):
        self.h.cfg['study_binding']['question_conditioned']=True
        bogus=dict(name='Ruby',identity=1,conditions=7,findings=[dict(text='It was 77 at night.',result=[2],context=[1])])
        with patch.object(sb,'ask',return_value=(bogus,{},None)):
            node=sb.map_for_question(self.h,self.s,self.lines)
        self.assertFalse(node['name']);self.assertNotIn('conditions',node['edges'])
        self.assertEqual(node['findings'][0]['result'],['p#a1'])
        with patch.object(sb,'ask',side_effect=AssertionError('numeric guard bypass')):
            check=sb.check(None,node,node['findings'][0],self.s.spans,'x')
        self.assertFalse(check['accepted']);self.assertIn('number',check['flags'])

    def test_error_not_early_admission(self):
        self.h.cfg['study_binding']['question_conditioned']=True
        with patch.object(sb,'ask',return_value=({'identity':1,'name':'Cobalt'},None,'decode')):
            node=sb.map_for_question(self.h,self.s,self.lines)
        self.assertEqual((node['error'],node['findings'],node['name']),('decode',[],''))

    def test_no_implicit_opt_in(self):
        for v in ('true',1,None,[]):
            self.h.cfg['study_binding']['question_conditioned']=v
            self.assertRaises(ValueError,sb.map_for_question,self.h,self.s,self.lines)
        self.h.cfg['study_binding']['question_conditioned']=True
        for value in (' ',None):
            self.s.question=value
            self.assertRaises(ValueError,sb.map_for_question,self.h,self.s,self.lines)
        self.h.llm.chat.assert_not_called()


if __name__ == '__main__':
    unittest.main()
