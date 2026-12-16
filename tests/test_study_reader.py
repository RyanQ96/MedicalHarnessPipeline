"""A result may use context from its paper but never borrow a result across studies."""
import unittest
from unittest.mock import Mock

from medharness import study_reader
from medharness.pipeline import State


def span(sid, text, key="a", view="abstract"):
    return dict(id=sid, key=key, text=text, view=view)


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.spans = [span("a#1", "In trial TEST, NCT01234567, adults were assigned to drug X or aspirin."),
                      span("a#2", "Bleeding decreased by 18% after 2 months with drug X."),
                      span("a#3", "Other events decreased by 9% after 3 months."),
                      span("b#1", "Children were given placebo.", key="b"),
                      span("a#t", "A landmark study", view="title")]
        self.item = dict(result=2, population="adults", comparator="aspirin", intervention="drug X",
                         outcome="Bleeding", study="TEST", magnitude="18%", follow_up="2 months",
                         direction="decrease")

    def test_result_and_context_follow_original_ids(self):
        f, = study_reader.validate([self.item], self.spans)
        self.assertEqual(f["id"], "a#2")
        self.assertEqual(f["claim"], self.spans[1]["text"])
        self.assertEqual(f["anchors"]["comparator"], "a#1")
        self.assertEqual(f["spans"], ["a#2", "a#1"])
        self.assertEqual(f["registration"], "NCT01234567")
        self.assertEqual(f["registration_sentence"], self.spans[0]["text"])
        self.assertEqual(f["design"], "unknown")

    def test_fields_require_matching_paper_and_complete_measurement(self):
        for v in ["9%", "8%", "18", "18% after 3 months"]:
            row = dict(self.item, magnitude=v, population="Children", comparator="placebo", design="landmark")
            f, = study_reader.validate([row], self.spans)
            for k in ("magnitude", "population", "comparator", "design"):
                self.assertEqual(f[k], "unknown")
                self.assertNotIn(k, f["anchors"])

    def test_bad_indices_and_unsubstantiated_null_effect(self):
        items = [dict(self.item, result=x) for x in (True, -1, 0, "2", 5, 6)]
        self.assertEqual(study_reader.validate(items + [None], self.spans), [])
        f, = study_reader.validate([dict(self.item, direction="no_difference"), self.item], self.spans)
        self.assertEqual(f["direction"], "unknown")

    def test_invalid_completion_has_no_findings(self):
        llm = Mock()
        llm.chat.return_value = {"findings": [self.item]}, {"finish": "length"}
        rows, usage, error = study_reader.extract(llm, "Question", "Title", self.spans, {})
        self.assertFalse(rows)
        self.assertEqual(usage["finish"], "length")
        self.assertEqual(error, "incomplete")
        llm.chat.side_effect = RuntimeError("offline")
        self.assertFalse(study_reader.extract(llm, "Question", "Title", self.spans, {})[0])

    def test_shortlist_uses_visible_titles_not_answer(self):
        s = State("q", "How did the outcomes change?", answer=[dict(text="Private draft.", spans=[])])
        s.events = [dict(stage="retrieve", top=[("a", .9), ("b", .6)], dense_hits=["c"])]
        s.docs = {k: dict(key=k, year=2020, abstract=k, title=k, pub_types=[]) for k in "abc"}
        llm = Mock()
        llm.chat.return_value = {"articles": [2, 2, 0, -4, 5, True]}, {}
        keys, _, _ = study_reader.shortlist(llm, s, {})
        self.assertEqual(keys, ["a", "c"])
        self.assertNotIn("Private draft", str(llm.chat.call_args))
