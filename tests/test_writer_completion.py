"""Default-off comparison completion. Tests use synthetic sources, no live endpoints."""
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import full_writer as writer, comparison_completion as cmp
from test_writer_delivery import state_fixture, Reply


class Comparison(unittest.TestCase):
    def setUp(self):
        self.base = state_fixture()
        self.base.answer[0]['text'] = 'Unused card summary.'
        self.config = dict(enabled=True,order='uses_first',revision='complete_comparisons')
        self.draft = dict(sentences=[dict(uses=['U1'],text='Scores rose.'),dict(uses=['U2'],text='Scores fell.')])
        self.edits = dict(sentence2='Scores fell in children.',sentence1='Scores rose in adults.')
        guard = patch.object(writer,'HTTPConnection',side_effect=AssertionError('no HTTP'))
        guard.start()
        self.addCleanup(guard.stop)

    def run_case(self,edits=None,changes=None):
        s = deepcopy(self.base)
        fake = Reply({'write':dict(value=self.draft),'complete':dict(value=self.edits if edits is None else edits),
                      **(changes or {})})
        writer.deliver(SimpleNamespace(cfg=dict(full_writer=self.config)),s,backend=fake)
        return s,fake.calls

    def test_excerpts_are_inline_and_local(self):
        s,calls = self.run_case()
        self.assertEqual([name for name,body in calls],['write','complete','local','whole'])
        self.assertEqual(s.cost()['llm_calls'],4)
        original = deepcopy(self.base)
        b0 = Reply({'write':dict(value=self.draft)})
        writer.deliver(SimpleNamespace(cfg=dict(full_writer=dict(self.config,revision='original'))),original,backend=b0)
        self.assertEqual(b0.calls[0],calls[0])
        self.assertEqual(original.events[-1]['candidate'],s.events[-1]['first_draft'])
        self.assertEqual([r['spans'] for r in s.answer],[r['spans'] for r in original.answer])
        wire = json.loads(calls[1][1])
        self.assertEqual(wire['model'],writer.protocol.QWEN)
        self.assertFalse(wire['chat_template_kwargs']['enable_thinking'])
        view = json.loads(wire['messages'][1]['content'])
        self.assertEqual(set(view),{'question','positions'})
        self.assertNotIn('Unused card summary',str(view))
        self.assertNotIn('Existing cross-study',str(view))
        self.assertEqual([[x['text'] for x in y['excerpts']] for y in view['positions']],
                         [['Scores rose.','We studied adults.'],['Scores fell in children.']])
        self.assertEqual([r['text'] for r in s.answer],[self.edits['sentence1'],self.edits['sentence2']])
        self.assertEqual(json.loads(calls[2][1])['messages'][0]['content'],writer.protocol.ATOM)
        self.assertEqual(json.loads(calls[3][1])['messages'][0]['content'],writer.protocol.WHOLE)

    def test_unchanged_is_allowed_and_still_charged(self):
        s,calls = self.run_case({'sentence1':'Scores rose.','sentence2':'Scores fell.'})
        self.assertFalse(s.events[-1]['fallback'])
        self.assertEqual(s.answer,s.events[-1]['first_draft'])
        self.assertEqual(len(calls),4)

    def test_wrong_shapes_never_substitute_b0(self):
        for edits in [dict(sentence1='X.'),dict(self.edits,other='Y.'),dict(self.edits,sentence2='  '),
                      dict(self.edits,sentence2=['Y.'])]:
            s,calls = self.run_case(edits)
            self.assertTrue(s.events[-1]['fallback'])
            self.assertEqual(s.answer,self.base.answer)
            self.assertEqual(s.evidence,self.base.evidence)
            self.assertEqual(len(calls),2)
            self.assertTrue(s.events[-1]['first_draft'])
        s,calls=self.run_case(changes={'local':{'value':{'sentences':[]}}})
        self.assertEqual(s.answer,self.base.answer)
        self.assertTrue(s.events[-1]['fallback'])
        self.assertEqual(len(calls),3)

    def test_empty_after_original_admission_is_failure(self):
        s,calls=self.run_case(changes={'whole':dict(value=dict(residual_safe=True,reject=[1,2],defect='wrong'))})
        self.assertEqual(len(calls),4)
        self.assertEqual(s.events[-1]['reason'],'empty_after_admission')
        self.assertEqual(s.answer,self.base.answer)
        self.assertEqual(s.events[-1]['admitted'],[])

    def test_only_enabled_for_uses_first(self):
        self.config.update(order='text_first')
        s,calls=self.run_case()
        self.assertFalse(calls)
        self.assertEqual(s.answer,self.base.answer)

    def test_strictly_preserves_positions_and_paths(self):
        rows=[dict(text='X.',source_ids=['S2','S1']),dict(text='Y.',source_ids=['S2'])]
        before=deepcopy(rows)
        result=cmp.apply(rows,self.edits)
        self.assertEqual(rows,before)
        self.assertEqual(result[0]['source_ids'],['S2','S1'])
        with self.assertRaises(ValueError):
            cmp.apply(rows,dict(sentence1='X.',sentence3='Y.'))
