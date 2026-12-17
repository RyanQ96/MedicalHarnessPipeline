"""Arm E repairs only grounded, omitted findings from the same draft and paper."""
import copy
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from medharness import export
from medharness.oracle_repair import repair_dropped
from medharness.pipeline import State


def usage(model):
    return dict(model=model, prompt=25, completion=16, seconds=0.01, finish="stop")


def verdict(status):
    return dict(status=status, issue="Unverified threshold", repair="", flags=["inequality"])


class OracleRepairTest(unittest.TestCase):
    def setUp(self):
        self.h = SimpleNamespace(cfg={"focus": {"max_sentences": 4},
                                      "verifier": {"base_url": "unused", "model": "checker"}}, llm=Mock())
        s = self.s = State("pond", "What effects were seen at different temperatures?")
        lines = {"a": "Light altered feeding time.", "b": "Warm water shortened tadpole development.",
                 "c": "Warm water was defined as ≥20 degrees.", "d": "Cold water increased egg mortality.",
                 "e": "Other paper.", "f": "Never in the window.", "g": "Paper title."}
        s.docs = {"1": dict(pmid="1", title=lines["g"], abstract=" ".join(lines[i] for i in "abcdf")),
                  "2": dict(pmid="2", abstract=lines["e"])}
        for i, text in lines.items():
            s.spans[i] = dict(id=i, key="2" if i == "e" else "1", text=text, view="title" if i == "g" else "abstract")
        s.evidence = list(lines)
        self.visible = list("abcdeg")
        self.draft = [dict(text=lines["a"], spans=["a"]),
                      dict(text="Warm water at 20 degrees or higher shortened tadpole development.", spans=["b"]),
                      dict(text=lines["d"], spans=["d"])]
        s.answer = [self.draft[0], self.draft[2]]
        s.events = [
            dict(stage="focus_write", answer=self.draft, seconds=0),
            dict(stage="check_sentence", sentence_id="A2", action="original", candidate=self.draft[1],
                 verdict=verdict("partial"), seconds=0),
            dict(stage="compose", selected=["A1", "A3"], answer=s.answer, seconds=0),
        ]
        self.proposed = dict(text="Warm water (≥20 degrees) shortened tadpole development.",
                             evidence=["E1", "E2"], quote="shortened tadpole development")
        self.h.llm.chat.return_value = (self.proposed, usage("writer"))
        check = patch("medharness.grounding.verify")
        self.check = check.start()
        self.addCleanup(check.stop)
        self.check.return_value = (verdict("supported"), usage("checker"))

    def repair(self, **kwargs):
        state = copy.deepcopy(self.s)
        repaired = repair_dropped(self.h, state, self.draft, visible=self.visible, **kwargs)
        self.assertIs(repaired, state)
        self.assertEqual(repaired.events[:len(self.s.events)], self.s.events)
        self.assertEqual(repaired.events[-1]["stage"], "oracle_repair")
        return repaired

    def test_repair_is_anchored_inserted_in_order_and_costed(self):
        s = self.repair()
        self.assertEqual(s.events[-1]["selected"], ["A1", "A2", "A3"])
        self.assertEqual(s.events[-1]["added"], ["A2"])
        self.assertEqual(s.answer[::2], self.s.answer)
        self.assertEqual(s.answer[1], dict(text=self.proposed["text"], spans=["b", "c"]))
        self.assertFalse(export.verbatim_issues(s))
        self.assertEqual(s.cost()["llm_calls"], 2)
        self.assertEqual(self.check.call_args.args[2], [s.spans[k]["text"] for k in "bc"])
        prompt = json.loads(self.h.llm.chat.call_args.args[0][1]["content"])
        self.assertEqual(prompt["original"], ["E1"])
        self.assertEqual(set(prompt["lines"].values()), {s.spans[i]["text"] for i in "abcd"})

    def test_failed_or_missing_recheck_leaves_c_intact(self):
        for status in ("partial", "contradicted", "insufficient", "unavailable"):
            self.check.return_value = (verdict(status), usage("checker"))
            self.assertEqual(self.repair().answer, self.s.answer)
        self.assertEqual(self.check.call_count, 4)

    def test_refuse_stale_unavailable_contradicted_or_already_supported(self):
        for status in ("supported", "unavailable", "contradicted"):
            self.s.events[-2]["verdict"] = verdict(status)
            self.assertEqual(self.repair().answer, self.s.answer)
        self.s.events[-2]["verdict"] = verdict("partial")
        self.s.events[-2]["candidate"] = dict(text="Stale sentence.", spans=["b"])
        self.assertEqual(self.repair().answer, self.s.answer)
        self.s.events[-2]["candidate"] = self.draft[1]
        self.s.events[-1]["verifier_unavailable"] = True
        self.assertEqual(self.repair().answer, self.s.answer)
        self.h.llm.chat.assert_not_called()

    def test_no_unsupported_id_unanchored_duplicate_or_repeat(self):
        for changes in (dict(evidence=["E15"]), dict(quote="invented finding"), dict(evidence=["E2"]),
                        dict(text=self.draft[1]["text"], evidence=["E1"]),
                        dict(text=self.draft[0]["text"]), dict(text=self.proposed["text"] + " More details."),
                        dict(text="Warm water changed tadpole development [1]."), dict(text="")):
            self.h.llm.chat.return_value = (dict(self.proposed, **changes), usage("writer"))
            self.assertEqual(self.repair().answer, self.s.answer)
        self.check.assert_not_called()

    def test_budget_and_provenance_fail_closed(self):
        self.assertEqual(self.repair(max_attempts=0).answer, self.s.answer)
        self.h.cfg["focus"]["max_sentences"] = 2
        self.assertEqual(self.repair().answer, self.s.answer)
        self.h.cfg["focus"]["max_sentences"] = 3
        self.s.docs["1"]["abstract"] = "Unrelated abstract."
        self.assertEqual(self.repair().answer, self.s.answer)
        self.h.llm.chat.assert_not_called()

    def test_attempt_cap_applies_even_if_writer_abstains(self):
        self.draft.append(dict(text="Warm water altered tadpole activity.", spans=["b"]))
        self.s.events.insert(-1, dict(stage="check_sentence", sentence_id="A4", action="original",
                                     candidate=self.draft[-1], verdict=verdict("insufficient"), seconds=0))
        self.h.llm.chat.return_value = (dict(text="", evidence=[], quote=""), usage("writer"))
        s = self.repair(max_attempts=1)
        self.assertEqual(s.answer, self.s.answer)
        self.assertEqual(s.events[-1]["attempts"], 1)
        self.h.llm.chat.assert_called_once()

    def test_no_overlapping_or_cross_paper_repair(self):
        self.draft[2]["text"] = "Tadpole development shortened in warm water (≥20 degrees)."
        self.assertEqual(self.repair().answer, self.s.answer)
        self.check.assert_not_called()
        self.h.llm.chat.reset_mock()
        self.draft[1]["spans"].append("e")
        self.assertEqual(self.repair().answer, self.s.answer)
        self.h.llm.chat.assert_not_called()

    def test_no_retry_and_no_reuse_of_prior_pass(self):
        self.s.events.insert(-1, dict(stage="focus_write", seconds=0, answer=self.draft))
        self.assertEqual(self.repair().answer, self.s.answer)
        self.h.llm.chat.assert_not_called()
        self.s.events.pop(-2)
        self.h.llm.chat.side_effect = RuntimeError("unavailable")
        s = self.repair()
        self.assertEqual(s.answer, self.s.answer)
        self.assertEqual(s.events[-1]["attempts"], 1)
        self.check.assert_not_called()
