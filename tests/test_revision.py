"""Offline checks for incremental answer updates and preservation of citations."""
import copy
import json
import unittest
from unittest.mock import Mock

from medharness.pipeline import Harness, State
from medharness.revision import revise


def edit(op, sentence=0, text="Risk fell by 5%.", ids=("E1",), quote="Risk fell by 5%"):
    return dict(op=op, sentence=sentence, text=text, evidence=list(ids), quote=quote)


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.s = State("q", "What changed?")
        for sid, source in [("new", "Risk fell by 5% (95% CI 2% to 8%) in adults."),
                            ("old", "Risk fell."), ("other", "Pain did not change."),
                            ("title", "Study title."), ("duplicate", "Risk fell.")]:
            self.s.docs[sid] = dict(title="Study")
            self.s.spans[sid] = dict(id=sid, key=sid, view="title" if sid == "title" else "abstract", text=source)
        self.s.answer = [dict(text="Risk fell.", spans=["old"]), dict(text="Pain did not change.", spans=["other"])]
        self.s.evidence = ["new", "other", "old", "title", "duplicate"]
        self.s.events = [dict(stage="select", spans=["old", "other"]), dict(stage="compose", answer=self.s.answer),
                         dict(stage="select", spans=self.s.evidence)]
        self.llm = Mock()
        self.usage = dict(prompt=123, completion=10, seconds=1, finish="stop")

    def apply(self, *edits, **cfg):
        before = copy.deepcopy(self.s)
        block, emap = Harness.evidence_block(None, self.s)
        self.llm.chat.return_value = (dict(changes=list(edits)), self.usage)
        answer, usage, changes = revise(self.llm, self.s, block, emap, cfg)
        self.assertEqual(before, self.s)
        self.assertEqual(json.loads(json.dumps(changes)), changes)
        self.assertTrue(all(c["support"] == "unverified" for c in changes))
        return answer, usage, changes

    def test_reordered_selection_and_duplicate_passages_do_not_trigger_rewrite(self):
        self.s.events[0]["spans"].append("new")  # previously seen but uncited
        answer, usage, changes = self.apply(edit("correct", 1))
        self.assertEqual(answer, self.s.answer)
        self.assertIsNone(usage)
        self.assertEqual([c["op"] for c in changes], ["keep", "keep"])
        self.llm.chat.assert_not_called()

    def test_qualification_keeps_prior_provenance_and_remaps_display_ids(self):
        answer, usage, changes = self.apply(edit("qualify", 1), max_tokens=800, max_changes=2)
        self.assertEqual(usage, self.usage)
        self.llm.chat.assert_called_once()
        call = self.llm.chat.call_args
        self.assertEqual(call.kwargs["max_tokens"], 800)
        user = call.args[0][-1]["content"]
        self.assertIn('"evidence": ["E3"]', user)
        self.assertIn("NEW IDs: E1\n", user)
        schema = call.args[1]["properties"]["changes"]
        self.assertEqual(schema["maxItems"], 2)
        self.assertNotIn("E4", schema["items"]["properties"]["evidence"]["items"]["enum"])
        self.assertEqual(answer, [dict(text="Risk fell by 5%.", spans=["old", "new"]), self.s.answer[1]])
        self.assertEqual([c["op"] for c in changes], ["qualify", "keep"])

    def test_correction_replaces_stale_citations(self):
        answer, _, changes = self.apply(edit("correct", 1), edit("retract", 1, ""))
        self.assertEqual(answer[0], dict(text="Risk fell by 5%.", spans=["new"]))
        self.assertEqual(answer[1], self.s.answer[1])
        self.assertEqual(changes[0]["op"], "correct")

    def test_addition_never_displaces_prior_sentences(self):
        answer, _, changes = self.apply(edit("add"), max_sentences=2)
        self.assertEqual(answer, self.s.answer)
        self.assertEqual(len(changes), 2)
        self.s.answer[0]["text"] = self.s.spans["old"]["text"] = "Risk increased in adults."
        answer, _, changes = self.apply(edit("add"), edit("add"), edit("retract", 1, ""), max_sentences=2)
        self.assertEqual(answer, [self.s.answer[1], dict(text="Risk fell by 5%.", spans=["new"])])
        self.assertEqual([c["op"] for c in changes], ["retract", "keep", "add"])
        self.assertEqual(changes[0]["spans"], ["new"])

    def test_invalid_edits_preserve_answer(self):
        invalid = [edit("correct", 0), edit("correct", 3), edit("add", 2),
                   edit("retract", 1, "", ids=()), edit("retract", 1, "", ids=("E3",), quote="Risk fell"),
                   edit("retract", 1, "", ids=("E4",), quote="Study title"), edit("correct", 1, ids=("E1", "E9")),
                   edit("qualify", 1, quote="Pain did not change."), edit("add", text="Risk fell by 50%."),
                   edit("add", text="Risk fell by 5% (95% CI 8% to 2%)."), edit("add", text="Risk fell [E1]."),
                   edit("add", text="Risk fell."), edit("retract", 1, "", quote="Risk"), None]
        answer, _, changes = self.apply(*invalid, max_changes=len(invalid))
        self.assertEqual(answer, self.s.answer)
        self.assertEqual([c["op"] for c in changes], ["keep", "keep"])

    def test_truncated_response_preserves_text_and_charges_usage(self):
        self.usage["finish"] = "length"
        answer, usage, _ = self.apply(edit("qualify", 1))
        self.assertEqual(answer, self.s.answer)
        self.assertEqual(usage, self.usage)

    def test_signed_numbers_cannot_be_changed(self):
        self.s.spans["new"]["text"] = "The treatment effect was −0.83."
        answer, _, _ = self.apply(edit("add", text="The effect was 0.83.", quote="effect was −0.83"))
        self.assertEqual(answer, self.s.answer)
        answer, _, _ = self.apply(edit("add", text="The effect was -0.83.", quote="effect was −0.83"))
        self.assertEqual(answer[-1], dict(text="The effect was -0.83.", spans=["new"]))
