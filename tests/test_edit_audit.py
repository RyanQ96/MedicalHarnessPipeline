"""Offline checks for the second pass over incremental answer edits."""
import copy
import json
import unittest
from unittest.mock import Mock

from medharness.edit_audit import audit
from medharness.pipeline import State


def verdict(**fields):
    d = dict(material=True, grounded=True, preserves=True, same_scope=True,
             contradiction=False, prior="supported", quote="Pain fell in adults", missing="")
    d.update(fields)
    return d


class EditAuditTests(unittest.TestCase):
    def setUp(self):
        self.s = State("q", "How did pain and sleep change?")
        for sid, text in [("old", "Participants reported less pain."), ("new", "Pain fell in adults."),
                          ("sleep", "Sleep improved."), ("objective", "Objective: To evaluate pain."),
                          ("title", "Pain in adults"), ("opposite", "Pain increased in adults.")]:
            self.s.spans[sid] = dict(view="title" if sid == "title" else "abstract", text=text)
        self.s.answer = [dict(text="Pain fell.", spans=["old"])]
        self.s.evidence = list(self.s.spans)
        self.keep = dict(op="keep", sentence=1, **self.s.answer[0])
        self.qualify = dict(op="qualify", sentence=1, text="Pain fell in adults.",
                            spans=["old", "new"], quote="Pain fell in adults")
        self.add = dict(op="add", sentence=0, text="Sleep improved.", spans=["sleep"], quote="Sleep improved")
        self.retract = dict(op="retract", sentence=1, text="", spans=["opposite"], quote="Pain increased")
        self.llm = Mock()
        self.usage = dict(prompt=50, completion=10, seconds=1, finish="stop")

    def apply(self, edits, result=None, **cfg):
        before = copy.deepcopy((self.s, edits))
        self.llm.chat.return_value = (result, self.usage)
        answer, usage, decisions = audit(self.llm, self.s, edits, cfg)
        self.assertEqual(before, (self.s, edits))
        self.assertEqual(json.loads(json.dumps(decisions)), decisions)
        return answer, usage, decisions

    def test_keeps_and_no_proposals_skip_call(self):
        for edits in ([], [self.keep]):
            self.assertEqual(self.apply(edits), (self.s.answer, None, []))
        self.llm.chat.assert_not_called()

    def test_one_batch_with_separate_evidence_and_ordered_decisions(self):
        result = dict(edit0=verdict(), edit1=verdict(prior="absent", quote="Sleep improved"))
        answer, usage, decisions = self.apply([self.qualify, self.add], result, audit_max_tokens=750)
        self.llm.chat.assert_called_once()
        self.assertEqual(usage, self.usage)
        call = self.llm.chat.call_args
        self.assertEqual(call.kwargs["max_tokens"], 750)
        self.assertEqual(call.args[1]["required"], ["edit0", "edit1"])
        edits = json.loads(call.args[0][-1]["content"])["edits"]
        self.assertEqual(edits["edit0"]["original_excerpts"], ["Participants reported less pain."])
        self.assertEqual(edits["edit0"]["fresh_results"], ["Pain fell in adults."])
        self.assertEqual(edits["edit1"]["fresh_results"], ["Sleep improved."])
        self.assertEqual([d["index"] for d in decisions if d["accepted"]], [0, 1])
        self.assertEqual(answer, [dict(text="Pain fell in adults.", spans=["old", "new"]),
                                  dict(text="Sleep improved.", spans=["sleep"])])

    def test_new_result_required_even_when_an_objective_has_other_citations(self):
        self.s.events = [dict(stage="select", spans=["new"]), dict(stage="compose")]
        for ids, quote in [(["objective", "opposite"], "To evaluate pain"),
                           (["new"], "Pain fell"), (["title"], "Pain in adults"),
                           (["opposite"], "Unquoted words"), (["missing"], "Pain increased")]:
            answer, usage, decisions = self.apply([dict(self.retract, spans=ids, quote=quote)])
            self.assertEqual(answer, self.s.answer)
            self.assertIsNone(usage)
            self.assertFalse(decisions[0]["accepted"])
        self.llm.chat.assert_not_called()

    def test_missing_original_or_lost_anchored_number_blocks_replacement(self):
        self.s.answer[0]["text"] = self.s.spans["old"]["text"] = "Pain fell by 8%."
        answer, _, decisions = self.apply([self.qualify])
        self.assertEqual(answer, self.s.answer)
        self.assertEqual(decisions[0]["reason"], "lost_prior_numbers")
        del self.s.spans["old"]
        answer, _, decisions = self.apply([self.retract])
        self.assertEqual(answer, self.s.answer)
        self.assertEqual(decisions[0]["reason"], "missing_evidence")
        self.llm.chat.assert_not_called()

    def test_corrections_need_an_error_and_preservation_of_supported_details(self):
        edit = dict(self.qualify, op="correct", spans=["new"])
        for fields in [{}, dict(prior="partial", preserves=False), dict(prior="absent"),
                       dict(prior="partial", missing="Population is unspecified.")]:
            answer, _, decisions = self.apply([edit], dict(edit0=verdict(**fields)))
            self.assertEqual(answer, self.s.answer)
            self.assertFalse(decisions[0]["accepted"])
        answer, _, decisions = self.apply([edit], dict(edit0=verdict(prior="partial")))
        self.assertEqual(answer, [dict(text=edit["text"], spans=["new"])])
        self.assertTrue(decisions[0]["accepted"])

    def test_retraction_requires_explicit_same_scope_refutation_of_unsupported_claim(self):
        base = verdict(prior="unsupported", contradiction=True, quote="Pain increased in adults")
        for override in [dict(contradiction=False), dict(prior="partial"), dict(prior="supported"),
                         dict(same_scope=False), dict(quote="Pain fell in adults"), dict(quote="")]:
            answer, _, decisions = self.apply([self.retract], dict(edit0={**base, **override}))
            self.assertEqual(answer, self.s.answer)
            self.assertFalse(decisions[0]["accepted"])
        self.s.answer.append(dict(text="Sleep improved.", spans=["sleep"]))
        answer, _, decisions = self.apply([self.retract], dict(edit0=base))
        self.assertTrue(decisions[0]["accepted"])
        self.assertEqual(answer, [self.s.answer[1]])

    def test_additions_have_their_own_evidence_and_do_not_displace_restored_text(self):
        base = verdict(prior="absent", quote="Sleep improved")
        for override in [dict(grounded=False), dict(material=False), dict(quote="Pain fell in adults")]:
            answer, _, decisions = self.apply([self.qualify, self.add],
                                               dict(edit0=verdict(), edit1={**base, **override}))
            self.assertEqual([d["accepted"] for d in decisions], [True, False])
            self.assertEqual([a["text"] for a in answer], [self.qualify["text"]])
        answer, _, decisions = self.apply([self.retract, self.add],
                                           dict(edit0=verdict(), edit1=base), max_sentences=1)
        self.assertEqual(answer, self.s.answer)
        self.assertEqual(decisions[1]["reason"], "sentence_limit")

    def test_invalid_batch_restores_whole_draft_and_records_usage(self):
        complete = dict(edit0=verdict(), edit1=verdict(prior="absent", quote="Sleep improved"))
        for result in [None, {}, dict(edit0=verdict()), dict(complete, edit1=verdict(material="true")),
                       dict(complete, edit1={}), complete]:
            if result is complete:
                self.usage["finish"] = "length"
            answer, usage, decisions = self.apply([self.qualify, self.add], result)
            self.assertEqual(answer, self.s.answer)
            self.assertEqual(usage, self.usage)
            self.assertEqual([d["reason"] for d in decisions], ["invalid_batch", "invalid_batch"])

    def test_request_failure_preserves_original_and_reports_failure(self):
        self.llm.chat.side_effect = RuntimeError("request failed")
        answer, usage, decisions = self.apply([self.keep, self.add])
        self.assertEqual(answer, self.s.answer)
        self.assertIsNone(usage)
        self.assertEqual(decisions[0]["index"], 1)
        self.assertEqual(decisions[0]["reason"], "audit_failed")
