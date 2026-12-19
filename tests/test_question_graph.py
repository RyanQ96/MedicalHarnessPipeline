import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from medharness import question_graph as qg
from medharness.pipeline import State


class QuestionGraphTest(unittest.TestCase):
    def setUp(self):
        self.s = State("fixture", "Which patients improved after six weeks?")
        self.lines = [dict(key=k, id=str(i), text=v, view="title" if i == 1 else "abstract")
                      for i,(k,v) in enumerate([("A","Trial"), ("A","Adults enrolled."),
                                                ("A","Improvement was seen."), ("B","Children enrolled.")],1)]
        self.s.spans = {r["id"]: r for r in self.lines}
        self.s.docs = {"A":dict(year=2020),"B":dict(year=2022)}
        self.valid = dict(result=3, request="Which patients", population=2, identity=1)
        self.h = SimpleNamespace(llm=Mock())
        self.h.llm.chat.return_value = dict(links=[self.valid]), dict(finish="stop")

    def test_only_grounded_pointers(self):
        invalid = [dict(result=i) for i in (-1,0,1,5,True)]
        invalid += [dict(population=i) for i in (4,-1,9,"2",True)]
        invalid.append(dict(request="The second report"))
        self.assertEqual(qg.sanitize(self.s.question, self.lines,
                                    [dict(self.valid, **bad) for bad in invalid]+[self.valid]*2),[self.valid])

    def test_same_evidence_and_pointer_order(self):
        emap = {f"E{i}":str(i) for i in range(1,5)}
        first = qg.initial(self.h,self.s,emap)
        self.assertEqual(qg.initial(self.h,self.s,emap),first)
        self.assertIn('"result": "E3"',first[1])
        self.assertIn('"population": "E2"',first[1])
        self.assertEqual(self.h.llm.chat.call_count,1)
        data = json.loads(self.h.llm.chat.call_args.args[0][1]["content"])
        self.assertEqual(data["reports"][0]["publication_year"],2020)
        self.assertEqual(len(data["reports"]),2)
        qg.initial(self.h,self.s,dict(reversed(list(emap.items()))))
        self.assertEqual(self.h.llm.chat.call_count,2)
        self.assertEqual(self.s.events[-1]["links"],[])

    def test_report_scope_and_failure(self):
        with self.assertRaises(ValueError):
            qg.report(self.h,self.s.question,self.lines,2020)
        self.h.llm.chat.return_value = dict(links=[self.valid]),dict(finish="length")
        event,_ = qg.report(self.h,self.s.question,self.lines[:3],2020)
        self.assertEqual(event["links"],[])
        self.assertEqual(event["error"],"incomplete")
        self.assertNotIn("Children",self.h.llm.chat.call_args.args[0][1]["content"])
