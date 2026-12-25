"""CMP25 output headroom. Tiny non-medical inputs and no transport."""
import json
import unittest
from types import SimpleNamespace as Obj
from unittest.mock import Mock

from medharness import result_memory as rm


class Headroom(unittest.TestCase):
    def inputs(self):
        texts = [f'Warehouse {i} sorted more parcels per minute.' for i in range(8)]
        state = Obj(question='Compare warehouse throughput.', events=[], spans={
            str(i): dict(id=str(i), text=v, key='inventory', view='abstract')
            for i,v in enumerate(texts)})
        client = Mock()
        return Obj(cfg={'claim_verification':{'workers':1}},llm=client), state, texts

    def test_pass_complete_reply_above_old_limit(self):
        h, s, texts = self.inputs()
        rows = [dict(line=i, quote=t, outcome='parcels', effect='more') for i,t in enumerate(texts, 1)]
        h.llm.chat.return_value = ({'results':rows},dict(completion=1820, finish='stop'))
        cache = rm.prepare(h,s,list(s.spans))
        self.assertEqual(len(cache),8)
        self.assertEqual(len(s.events[0]['results']),8)
        h.llm.chat.assert_called_once()
        args,kwargs = h.llm.chat.call_args
        self.assertEqual(kwargs,{'max_tokens':3200})
        self.assertEqual(list(json.loads(args[0][1]['content'])['lines'].values()),texts)
        self.assertEqual(args[1]['properties']['results']['maxItems'],8)
        self.assertEqual(args[0][0]['content'],rm._READ)
        self.assertEqual(s.events[0]['usage']['completion'],1820)

    def test_reject_truncated_prefix_even_if_parseable(self):
        h,s,texts = self.inputs()
        h.llm.chat.return_value = ({'results':[dict(line=1,quote=texts[0],effect='more')]},
                                   dict(completion=3200,finish='length'))
        self.assertFalse(rm.prepare(h,s,['0']))
        self.assertEqual(s.events[0]['error'],'incomplete')
        h.llm.chat.assert_called_once()

    def test_only_new_token_limit_on_new_question(self):
        h,s,texts = self.inputs()
        h.llm.chat.return_value = ({'results':[]},dict(completion=7,finish='stop'))
        self.assertFalse(rm.prepare(h,s,list(s.spans)))
        self.assertFalse(rm.prepare(h,s,list(s.spans)))
        h.llm.chat.assert_called_once()
        self.assertEqual(h.llm.chat.call_args.kwargs['max_tokens'],3200)
