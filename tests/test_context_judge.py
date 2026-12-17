"""Exercise v3's context and evidence boundaries without model access."""
import json
import unittest
from unittest.mock import Mock

from medharness import context_judge as judge


GOLD = dict(qid="q", question="How did the treatment affect sleep?",
            nuggets=[dict(id="f", text="The treatment improved sleep duration and quality in adults.",
                          key_elements=["hidden rubric"], source_span="hidden evidence")],
            pmids=["999999"])
ANSWER = dict(metadata=dict(info_need_id="q", info_need=GOLD["question"]), sentences=[
    {"sentence1": dict(text="The treatment increased sleep duration in adults.", supported_citations=["2"])},
    {"sentence2": dict(text="The same adults reported better sleep quality.", supported_citations=["7", "2"])},
    {"sentence3": dict(text="Children were also interviewed.", supported_citations=["3"])}],
    references=[dict(reference_id=2, ref_excerpt="Adults slept longer with treatment.", record_id="PMID: 555555"),
                dict(reference_id="7", ref_excerpt="The group reported better sleep quality."),
                dict(reference_id="3", ref_excerpt="The survey included children.")])
FULL = dict(match="full", sentences=[1, 2], reason="Same participants.")
FIRST = dict(sentence=1, reference="2", quote="Adults slept longer")
SECOND = dict(sentence=2, reference="7", quote="better sleep quality")
YES = dict(support="supported", evidence=[FIRST, SECOND], risk="", reason="Both endpoints reported.")


def model(*responses):
    mock = Mock()
    mock.chat.side_effect = [(result, dict(finish="stop", completion=i)) for i, result in enumerate(responses, 1)]
    return mock


class ContextJudgeTests(unittest.TestCase):
    def test_match_sees_whole_answer_and_support_only_selected_sentences_with_their_own_excerpts(self):
        llm = model(dict(FULL, sentences=[2, 1, 1]), YES)
        result = judge.assess(llm, ANSWER, GOLD)
        self.assertFalse(result["calibrated"])
        self.assertEqual(result["protocol"], judge.PROTOCOL)
        self.assertEqual(result["counts"], dict(reference=1, matched=1, supported=1, covered=1, risky=0))
        self.assertEqual(result["facts"][0]["references"], ["2", "7"])
        self.assertEqual(result["facts"][0]["sentences"], [1, 2])
        self.assertEqual([u["completion"] for u in result["usage"]], [1, 2])
        match, support = [json.loads(c.args[0][-1]["content"]) for c in llm.chat.call_args_list]
        self.assertEqual(set(match), {"question", "reference", "sentences"})
        self.assertEqual(match["reference"], GOLD["nuggets"][0]["text"])
        self.assertEqual(match["sentences"], {str(i): entry[f"sentence{i}"]["text"]
                                              for i, entry in enumerate(ANSWER["sentences"], 1)})
        self.assertEqual(set(support), {"sentences", "excerpts"})
        self.assertEqual(support["excerpts"], {"2": "Adults slept longer with treatment.",
                                                "7": "The group reported better sleep quality."})
        self.assertEqual(support["sentences"], [
            dict(sentence=1, text=match["sentences"]["1"], citations=["2"]),
            dict(sentence=2, text=match["sentences"]["2"], citations=["7", "2"])])
        json.dumps(result)

    def test_no_reference_or_source_can_complete_a_partial_answer(self):
        for label in ("absent", "partial", "contradiction"):
            llm = model(dict(FULL, match=label, sentences=[] if label == "absent" else [1]))
            fact = judge.assess(llm, ANSWER, GOLD)["facts"][0]
            self.assertEqual(fact["match"], label)
            self.assertEqual(fact["support"], "unchecked")
            self.assertFalse(fact["covered"])
            llm.chat.assert_called_once()
        llm = model()
        result = judge.assess(llm, dict(ANSWER, sentences=[], references=[]), GOLD)
        self.assertEqual(result["facts"][0]["match"], "absent")
        llm.chat.assert_not_called()

    def test_missing_excerpt_is_unscored_without_a_support_call(self):
        for refs in (ANSWER["references"][:1], [ANSWER["references"][0], dict(reference_id=7, ref_excerpt="  ")]):
            llm = model(FULL)
            fact = judge.assess(llm, dict(ANSWER, references=refs), GOLD)["facts"][0]
            self.assertEqual(fact["support"], "insufficient")
            self.assertFalse(fact["covered"])
            llm.chat.assert_called_once()

    def test_uncited_or_invented_quote_cannot_justify_any_sentence(self):
        for links in ([SECOND], [dict(FIRST, quote="invented"), SECOND], [dict(SECOND, sentence=1), SECOND],
                      [dict(FIRST, sentence=True), SECOND], [FIRST, SECOND, dict(FIRST, reference="3")],
                      [FIRST, dict(SECOND, quote="")]):
            result = judge.assess(model(FULL, dict(YES, evidence=links)), ANSWER, GOLD)
            self.assertEqual(result["facts"][0]["risk"], "unanchored")
            self.assertEqual(result["counts"]["supported"], 1)
            self.assertEqual(result["counts"]["covered"], 0)

    def test_stronger_claims_and_counterevidence_get_no_credit(self):
        for reply in (dict(YES, risk="Causal extrapolation"), dict(YES, support="contradiction"),
                      dict(YES, support="insufficient")):
            result = judge.assess(model(FULL, reply), ANSWER, GOLD)
            self.assertFalse(result["facts"][0]["covered"])
            self.assertEqual(result["counts"]["risky"], int(bool(reply["risk"])))

    def test_invalid_decisions_and_misaligned_inputs_are_errors(self):
        for value in (True, 0, -1, 4, "1"):
            with self.assertRaises(ValueError):
                judge.assess(model(dict(FULL, sentences=[value])), ANSWER, GOLD)
        for llm in (model(None), model(dict(FULL, match="unknown")), model(dict(FULL, sentences=[])),
                    model(FULL, dict(YES, support="yes"))):
            with self.assertRaises(ValueError):
                judge.assess(llm, ANSWER, GOLD)
        llm = Mock()
        llm.chat.return_value = FULL, {"finish": "length"}
        with self.assertRaises(ValueError):
            judge.assess(llm, ANSWER, GOLD)
        for a, g in ((ANSWER, dict(GOLD, qid="stale")), (ANSWER, dict(GOLD, question="stale")),
                     (dict(ANSWER, references=ANSWER["references"] * 2), GOLD),
                     (ANSWER, dict(GOLD, nuggets=GOLD["nuggets"] * 2))):
            with self.assertRaises(ValueError):
                judge.assess(model(), a, g)
