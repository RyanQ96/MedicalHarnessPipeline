"""Offline integration with W6 verification, including its stateful readback and export."""
import json
from copy import deepcopy
from unittest import TestCase
from unittest.mock import Mock, patch

from medharness import coverage_revision, export
from medharness.pipeline import Harness, State


def response(payload, finish="stop"):
    return payload, dict(prompt=10, completion=5, seconds=0.1, finish=finish)


class CoverageRevisionTests(TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.cfg = dict(claim_verification=dict(workers=1), verifier=dict(model="stub", base_url="local"))
        self.h.pmc = None
        self.s = State("hidden_id", "What were the effects of therapy on symptoms?",
                       plan=dict(facets=["Symptom relief"], queries=["private lead"]))
        self.add_doc("1", "Therapy reduced pain in adults.")
        self.add_doc("2", "Therapy reduced fever in adults.")
        self.add_doc("3", "Therapy reduced fever in an unrelated population.")
        first = self.h.spans_of(self.s.docs["1"])[1]
        self.s.spans[first["id"]] = first
        self.s.evidence = [first["id"]]
        self.s.answer = [dict(text=first["text"], spans=[first["id"]])]
        self.pool = ["1", "2"]
        self.gaps = [dict(subquestion="How did fever change?", query="fever")]
        self.rows = [dict(gap=1, text=self.s.docs["2"]["abstract"], evidence=[1])]
        self.ranked = ["C1"]
        self.prompts = {}
        self.h.llm = Mock()
        self.h.llm.chat.side_effect = self.writer
        verifier = patch("medharness.coverage_revision.LLM")
        self.verifier = verifier.start()
        self.addCleanup(verifier.stop)
        self.verifier.return_value.chat.return_value = response(dict(status="supported", repair="", issue=""))

    def add_doc(self, key, text):
        self.s.docs[key] = self.h._doc(dict(pmid=key, title="Research report " + key, abstract=text))

    def writer(self, messages, schema, max_tokens):
        field, = schema["properties"]
        self.prompts[field] = json.loads(messages[1]["content"])
        answers = dict(gaps=self.gaps, additions=self.rows, results=[], ranked=self.ranked)
        return response({field: answers[field]})

    def revise(self, **cfg):
        before = deepcopy(self.s)
        self.assertIs(coverage_revision.revise(self.h, self.s, self.pool, cfg), self.s)
        event = self.s.events[-1]
        self.assertEqual(event["stage"], "coverage_revision")
        self.assertEqual(self.s.answer[:len(before.answer)], before.answer)
        if not event["added"]:
            self.assertEqual((self.s.answer, self.s.docs, self.s.evidence, self.s.spans),
                             (before.answer, before.docs, before.evidence, before.spans))
        self.assertFalse(export.verbatim_issues(self.s))
        return event

    def test_private_plan_pool_boundary_and_full_claim_check(self):
        self.s.events.append(dict(stage="retrieve", seconds=0, private="prior trace"))
        event = self.revise()
        self.assertEqual(self.prompts["gaps"], dict(question=self.s.question, facets=["Symptom relief"],
                                                  answer=[self.s.docs["1"]["abstract"]]))
        self.assertEqual(set(self.prompts["additions"]["titles"]), {"2"})
        self.assertNotIn("unrelated", str(self.prompts))
        self.verifier.assert_called_once_with(**self.h.cfg["verifier"])
        self.assertEqual(self.s.answer[-1], dict(text=self.rows[0]["text"], spans=["2#a0"]))
        self.assertEqual(self.s.evidence, ["1#a0", "2#a0"])
        self.assertEqual(event["added"], ["C1"])
        self.assertEqual([e["action"] for e in self.s.events if e["stage"] == "claim_decision"], ["accept"])
        self.assertEqual(self.s.cost()["prompt_tokens"], 50)

    def test_priority_order_and_budget_matched_prefix(self):
        for term, key in [("nausea", "4"), ("itching", "5")]:
            self.add_doc(key, f"Therapy reduced {term} in adults.")
            self.pool.append(key)
            self.gaps.append(dict(subquestion=f"How did {term} change?", query=term))
            self.rows.append(dict(gap=len(self.gaps), text=self.s.docs[key]["abstract"], evidence=[len(self.gaps)]))
        self.ranked = ["C3", "C1", "C2"]
        initial = self.s.answer * 9
        for size, extra, count in [(9, 2, 3), (10, 5, 2), (9, 0, 1), (10, 0, 0)]:
            with self.subTest(size=size, extra=extra):
                self.s.answer = (initial * 2)[:size]
                event = self.revise(extra_sentences=extra)
                self.assertEqual(len(self.s.answer), size + count)
                self.assertEqual(event["added"], self.ranked[:count])
                self.assertEqual(event["matched"], self.ranked[:10 - size])
                self.assertLessEqual(event["extra_sentences"], 2)
                if count:
                    self.assertEqual(event["budget_omitted"], self.ranked[count:])
                    self.assertIn("itching", self.s.answer[size]["text"])

    def test_no_budget_complete_and_truncated_output(self):
        self.assertEqual(self.revise(max_new=0)["reason"], "no_budget")
        self.h.llm.chat.assert_not_called()
        self.gaps = []
        self.assertEqual(self.revise()["reason"], "complete")
        self.h.llm.chat.side_effect = [response(dict(gaps=[]), finish="length")]
        self.assertEqual(self.revise()["reason"], "plan_error")
        self.assertEqual(self.s.events[-2]["error"], "incomplete")
        self.assertEqual(self.s.cost()["llm_calls"], 2)
        self.verifier.assert_not_called()

    def test_bad_evidence_and_duplicates_never_reach_verification(self):
        self.gaps[0]["query"] += " pain"
        row = self.rows[0]
        self.rows = [dict(row, evidence=[1, 2])]
        self.assertEqual(self.revise()["reason"], "no_candidates")
        for change in [dict(evidence=[0]), dict(evidence=[True]), dict(evidence=[1, 999]), dict(gap=2),
                       dict(text="Therapy reduced fever [1]."), dict(text="First finding. Second finding."),
                       dict(text=self.s.answer[0]["text"].upper())]:
            with self.subTest(change=change):
                self.rows = [dict(row, **change)]
                self.assertEqual(self.revise()["reason"], "no_candidates")
        self.verifier.assert_not_called()

    def test_unsupported_unavailable_and_invalid_selection_never_fall_back(self):
        for status in ("contradicted", "unavailable"):
            self.verifier.return_value.chat.return_value = response(dict(status=status, issue="", repair=""))
            self.assertEqual(self.revise()["reason"], "no_verified_additions")
            self.assertNotIn("ranked", self.prompts)
        self.verifier.return_value.chat.return_value = response(dict(status="supported", issue="", repair=""))
        self.ranked = ["C9"]
        self.assertEqual(self.revise()["reason"], "selection_error")
        self.ranked = []
        self.assertEqual(self.revise()["reason"], "redundant")
        self.verifier.side_effect = RuntimeError("offline")
        self.assertEqual(self.revise()["error"], "RuntimeError")

    def test_selection_and_export_see_only_verified_narrowing(self):
        narrowed = self.rows[0]["text"]
        self.rows[0]["text"] = "Therapy reduced fever in adults aged 87."

        def writer(messages, schema, max_tokens):
            if "anchor" in schema["properties"]:
                return response(dict(anchor=1, context=[], status="missing", missing="age", narrower=narrowed))
            return self.writer(messages, schema, max_tokens)

        self.h.llm.chat.side_effect = writer
        self.verifier.return_value.chat.side_effect = [response(dict(valid=True)),
                                                       response(dict(status="supported", repair="", issue=""))]
        event = self.revise()
        self.assertEqual(event["added"], ["C1"])
        self.assertEqual(self.prompts["ranked"]["additions"], {"C1": narrowed})
        self.assertEqual(self.s.answer[-1]["text"], narrowed)
        self.assertNotIn("87", export.render(self.s, "team", "run")["response_str"])

    def test_only_authenticated_pmc_and_only_committed_on_success(self):
        self.s.docs["2"].update(pmcid="PMC20", title="Fever outcomes", abstract="")
        self.h.pmc = Mock()
        hit = dict(pmid="2", pmcid="PMC20", pid="PMC20:1", kind="p", section="Results",
                   text=self.rows[0]["text"])
        self.h.pmc._hits.return_value = [dict(hit, pmid="9")]
        self.assertEqual(self.revise()["reason"], "no_excerpts")
        self.h.pmc._hits.return_value = [hit, dict(hit, pid="PMC20:2", text="Fever was also recorded later.")]
        self.assertEqual(self.revise(max_chars=5)["reason"], "no_excerpts")
        self.ranked = []
        self.assertEqual(self.revise()["reason"], "redundant")
        self.ranked = ["C1"]
        self.assertEqual(self.revise()["added"], ["C1"])
        self.assertEqual(self.s.answer[-1]["spans"], ["PMC20:1.s0"])
        self.assertEqual(list(self.s.docs["2"]["passages"]), ["PMC20:1"])
        self.assertNotIn("PMC20:2.s0", self.s.spans)

    def test_recovered_draft_must_pass_fresh_verification(self):
        sp = self.h.spans_of(self.s.docs["2"])[1]
        self.s.spans[sp["id"]] = sp
        self.s.events.append(dict(stage="claim_decision", sentence_id="D2",
                                  result=dict(text=sp["text"], spans=[sp["id"]])))
        self.rows, self.ranked = [], ["R2"]
        self.assertEqual(self.revise()["reason"], "no_candidates")
        self.verifier.return_value.chat.return_value = response(dict(status="contradicted", issue="", repair=""))
        self.assertEqual(self.revise(evidence_first=True)["reason"], "no_verified_additions")
        self.verifier.return_value.chat.return_value = response(dict(status="supported", issue="", repair=""))
        self.assertEqual(self.revise(evidence_first=True)["added"], ["R2"])
        self.assertEqual(self.s.answer[-1]["text"], sp["text"])
