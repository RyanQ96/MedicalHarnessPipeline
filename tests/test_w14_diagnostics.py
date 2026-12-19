import unittest
from copy import deepcopy

from scripts.w14_scope import excluded
from scripts.w14_audit import audit_question
from scripts.w14_run import ARMS


class DiagnosticsTest(unittest.TestCase):
    def test_excluded_candidates_need_both_reviews_and_a_missing_row(self):
        r = {"text": "A result", "spans": ["X"]}
        response = {"violations": [{"id": "C1", "reason": "Different population."}]}
        t = dict(events=[dict(stage="scope_pool", candidates={"C1": r}),
                         dict(stage="scope_revision", response=response)],
                 answer=[], spans={"X": dict(key="1", text="Excerpt")},
                 docs={"1": dict(title="Trial", pmid="1")})
        self.assertEqual(excluded(t), [])
        t["events"].append(dict(stage="scope_appeal", response=response))
        self.assertEqual(excluded(t)[0]["sources"][0]["excerpt"], "Excerpt")
        t["answer"].append(r)
        self.assertEqual(excluded(t), [])

    def test_pair_audit_catches_mutated_text_even_with_same_id(self):
        traces = {}
        for arm in ARMS:
            events = [dict(stage="select", spans=["X"]), dict(stage="compose", answer=[])]
            for i in range(1, 1 if arm == "A" else int(arm[1])+1):
                kind = dict(B="REWRITE", C="MEMORY_REWRITE").get(arm[0], "SEARCH_FACET")
                events += [dict(stage="compose"), dict(stage="w14_step", round=i, action=kind,
                           target="", new_docs=0, new_spans=0, hints=arm[0] in "CE", changed=False,
                           evidence=["X"])]
            events.append(dict(stage="scope_selection", papers=["1"]))
            traces[arm] = dict(qid="1", question="Question", answer=[], events=events,
                               spans={"X": {"key": "1", "text": "Excerpt"}})
        self.assertEqual(audit_question(traces, {"1"})["E2"]["hint_steps"], 2)
        mutated = deepcopy(traces)
        mutated["D1"]["spans"]["X"]["text"] = "Different source"
        with self.assertRaisesRegex(ValueError, "different source excerpts"):
            audit_question(mutated, {"1"})
        traces["B1"]["events"][3]["hints"] = True
        with self.assertRaisesRegex(ValueError, "unexpected early memory"):
            audit_question(traces, {"1"})
