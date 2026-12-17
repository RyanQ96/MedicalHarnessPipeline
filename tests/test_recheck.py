"""No server required for the second-pass coverage checks."""
import json
import unittest
from unittest.mock import Mock

from medharness import calibration, context_judge, recheck
from medharness.evaluate import digest


ANSWER = dict(metadata=dict(info_need_id="q", info_need="What was measured?"),
              sentences=[{f"sentence{i}": dict(text=s, supported_citations=["1"])}
                         for i, s in enumerate(["Trial X enrolled adults.", "Hidden sentence.",
                                                "It measured blood pressure."], 1)],
              references=[dict(reference_id="1", ref_excerpt="Hidden excerpt.")])
GOLD = dict(qid="q", question="What was measured?", nuggets=[
    dict(id="f", text="Trial X measured blood pressure in adults.", source_span="Private source."),
    dict(id="g", text="Trial X measured sleep quality.")])
FULL = dict(id="f", match="full", sentences=[1, 3], risk="", support="supported", covered=True)
PARTIAL = dict(id="g", match="partial", sentences=[1], risk="", support="unchecked", covered=False)


def cached(fact):
    n = next(n for n in GOLD["nuggets"] if n["id"] == fact["id"])
    return dict(id="q/" + fact["id"], qid="q", facts=[fact], protocol=context_judge.PROTOCOL,
                answer_hash=digest(ANSWER), gold_hash=digest(dict(GOLD, nuggets=[n])))


ROWS = [cached(FULL), cached(PARTIAL)]


def review(**kwargs):
    llm = Mock()
    reply = dict(focus="blood pressure", quote="It measured blood pressure.", decision=True, reason="Both agree.")
    llm.chat.return_value = dict(reply, **kwargs), {"finish": "stop"}
    verdict = calibration.review_one(llm, recheck.tasks([ANSWER], [GOLD], ROWS)["q/f"])
    return verdict, json.loads(llm.chat.call_args.args[0][-1]["content"])


class RecheckTests(unittest.TestCase):
    def test_only_review_selected_sentence_text_against_one_target(self):
        yes, data = review()
        self.assertEqual(data, dict(premise=["Trial X enrolled adults.\nIt measured blood pressure."],
                                    target=GOLD["nuggets"][0]["text"], question=GOLD["question"]))
        out = recheck.combine([ANSWER], [GOLD], ROWS[::-1], [yes])
        self.assertEqual(set(out), {"q/f", "q/g"})
        self.assertTrue(out["q/f"]["covered"])
        self.assertFalse(out["q/g"]["covered"])
        self.assertIsNone(out["q/g"]["decision"])
        self.assertFalse(out["q/g"]["unanchored"])

    def test_veto_never_rescues_missing_support_or_an_invalid_anchor(self):
        no, _ = review(decision=False, quote="")
        self.assertFalse(recheck.combine([ANSWER], [GOLD], ROWS, [no])["q/f"]["accepted"])
        for update in (dict(quote="Hidden sentence."), dict(focus="Wrong focus")):
            result, _ = review(**update)
            item = recheck.combine([ANSWER], [GOLD], ROWS, [result])["q/f"]
            self.assertTrue(item["unanchored"])
            self.assertTrue(item["accepted"])
            self.assertFalse(item["covered"])
        yes, _ = review()
        for update in (dict(support="insufficient"), dict(risk="unanchored")):
            rows = [cached(dict(FULL, covered=False, **update)), cached(PARTIAL)]
            item = recheck.combine([ANSWER], [GOLD], rows, [yes])["q/f"]
            self.assertFalse(item["covered"])
            self.assertFalse(item["accepted"])

    def test_input_integrity(self):
        for change in (dict(id="wrong"), dict(qid="other"), dict(protocol="other"), dict(answer_hash="bad"),
                       dict(gold_hash=digest(GOLD)), dict(facts=[PARTIAL]), dict(facts=[FULL, PARTIAL])):
            with self.assertRaises(ValueError):
                recheck.tasks([ANSWER], [GOLD], [dict(ROWS[0], **change), ROWS[1]])
        for ids in ([], [True], [1, 1], [4], [0], [3, 1]):
            with self.assertRaises(ValueError):
                recheck.tasks([ANSWER], [GOLD], [cached(dict(FULL, sentences=ids)), cached(PARTIAL)])
        for rows in ([], ROWS[1:], ROWS + ROWS[:1], ROWS + [dict(ROWS[0], id="x")]):
            with self.assertRaises(ValueError):
                recheck.tasks([ANSWER], [GOLD], rows)
        for a in (dict(ANSWER, references=[]), dict(ANSWER, metadata=dict(info_need_id="q", info_need="Wrong"))):
            with self.assertRaises(ValueError):
                recheck.tasks([a], [GOLD], ROWS)

    def test_bad_or_stale_review_cannot_change_denominator(self):
        yes, _ = review()
        for reviews in ([], [yes, yes], [dict(yes, id="q/g")], [dict(yes, quote="Hidden sentence.")],
                        [dict(yes, decision=1)], [dict(yes, rubric="old")]):
            with self.assertRaises(ValueError):
                recheck.combine([ANSWER], [GOLD], ROWS, reviews)

    def test_no_full_match_needs_no_review(self):
        rows = [cached(dict(PARTIAL, id="f")), cached(PARTIAL)]
        self.assertEqual(recheck.tasks([ANSWER], [GOLD], rows), {})
        self.assertEqual(len(recheck.combine([ANSWER], [GOLD], rows, [])), 2)
