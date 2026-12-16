import copy
import json
import unittest

from medharness.evidence_memory import from_trace


def sample(events, final):
    return dict(qid="q", events=events, answer=final,
                docs={"1": dict(pmid="1", pmcid="PMC1"), "PMC2": dict(pmcid="PMC2"), "3": dict(pmid="3")},
                spans={"a": dict(key="1", view="abstract", text="A"),
                       "b": dict(key="1", view="abstract", text="B"),
                       "c": dict(key="PMC2", view="fulltext", section="Results", text="C")})


def sentence(*ids):
    return dict(text="Example.", spans=list(ids))


class EvidenceMemoryTests(unittest.TestCase):
    def test_span_history_and_final_verification(self):
        trace = sample([
            dict(stage="select", spans=["b", "a"]),
            dict(stage="compose", answer=[sentence("a", "b"), sentence("a")]),
            dict(stage="action", action=dict(kind="READ_FULLTEXT", target="PMC2")),
            dict(stage="select", spans=["b", "a", "c"]),
            dict(stage="compose", answer=[sentence("b"), sentence("c")]),
            dict(stage="select", spans=["c", "a"]),
            dict(stage="compose", answer=[sentence("c"), sentence("a")]),
            dict(stage="verify", removed=1),
        ], [sentence("a")])
        before = copy.deepcopy(trace)
        result = from_trace(trace)
        self.assertEqual(trace, before)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(set(result["documents"]), {"1", "PMC2"})
        self.assertIsNone(result["documents"]["PMC2"]["pmid"])
        self.assertEqual(result["spans"]["c"], trace["spans"]["c"])
        first, second, third = result["rounds"]
        self.assertEqual(first["selected"], ["b", "a"])
        self.assertEqual(first["cited"], {"a": [1, 2], "b": [1]})
        self.assertEqual(first["newly_cited"], ["a", "b"])
        self.assertEqual((second["select_event"], second["compose_event"]), (3, 4))
        self.assertEqual(second["action"]["target"], "PMC2")
        self.assertEqual(second["dropped"], ["a"])
        self.assertIn("a", second["selected"])
        self.assertEqual(second["retained"], ["b"])
        self.assertEqual(second["newly_cited"], ["c"])
        self.assertEqual(third["reappeared"], ["a"])
        self.assertEqual(third["newly_cited"], ["a"])
        self.assertIsNone(third["action"])
        self.assertEqual(third["cited"]["a"], [2])
        self.assertEqual(result["final"]["cited"], {"a": [1]})
        self.assertEqual(result["final"]["dropped"], ["c"])

    def test_previous_answer_survives_changed_selection(self):
        answer = [sentence("a")]
        result = from_trace(sample([
            dict(stage="select", spans=["a"]),
            dict(stage="compose", answer=answer),
            dict(stage="select", spans=["b"]),
            dict(stage="compose", kept_previous=True, answer=answer),
        ], answer))
        last = result["rounds"][-1]
        self.assertTrue(last["kept_previous"])
        self.assertEqual(last["selected"], ["b"])
        self.assertEqual(last["retained"], ["a"])
        self.assertEqual(result["spans"]["b"]["text"], "B")

    def test_no_evidence(self):
        result = from_trace(sample([dict(stage="select", spans=[]),
                                    dict(stage="compose", sentences=0, note="no evidence")], []))
        self.assertEqual(result["rounds"][0]["cited"], {})
        self.assertEqual(result["final"]["cited"], {})
        self.assertEqual(result["spans"], {})
