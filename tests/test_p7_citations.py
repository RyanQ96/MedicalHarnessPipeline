from copy import deepcopy
import unittest

from scripts.p7_citations import attach, validate


def fixture(aid="left", ids=("R3", "R1", "R2")):
    first, second, third = ids
    rows = [dict(text="Compared reports.", source_ids=list(ids)),
            dict(text="Other time.", source_ids=[second])]
    sources = {sid: dict(record_id=doc, text=text, title=None, year=None)
               for sid, doc, text in zip(ids, ("a", "a", "b"), ("result", "time", "estimate"))}
    answer = dict(answer_id=aid, sentences=rows, sources=sources)
    a = dict(links={third: "relevant", second: "irrelevant", first: "relevant"},
             reports={third: "partial", first: "full"}, cross="missing_side", why="Time missing.")
    b = dict(links={second: "relevant"}, reports={second: "full"},
             cross="missing_side", why="Other report missing.")
    ballot = dict(answer_id=aid, sentences=[a, b])
    return ({"i": dict(item_id="i", question="Compare?", answers=[answer])},
            {"i": dict(item_id="i", answers=[ballot])})


class CitationTests(unittest.TestCase):
    def setUp(self):
        self.items, self.votes = fixture()
        self.answer = self.items["i"]["answers"][0]
        self.ballot = self.votes["i"]["answers"][0]
        self.vote = self.ballot["sentences"][0]

    def test_two_readers_with_distinct_aliases(self):
        items, votes = fixture("right", ("X", "Y", "Z"))
        right = votes["i"]["answers"][0]
        right["sentences"][0]["links"]["Y"] = "uncertain"
        right["sentences"][0]["cross"] = "invalid"
        sides = [validate(self.items, self.votes), validate(items, votes)]
        first = [self.ballot, right]
        before = deepcopy((self.answer, first, sides))
        a, b = attach(self.answer, first, sides)
        self.assertEqual(before, (self.answer, first, sides))
        self.assertEqual(a["report_positions"], [1, 1, 2])
        self.assertEqual(a["readers"][0]["reports"], ["full", "partial"])
        self.assertEqual(a["irrelevant_any"], 1)
        self.assertEqual(a["irrelevant_both"], 0)
        self.assertEqual(a["uncertain_any"], 1)
        self.assertTrue(a["relation_error_both"])
        self.assertFalse(a["missing_side_both"])
        self.assertTrue(b["missing_side_both"])
        self.assertEqual(b["n_reports"], 1)
        self.assertEqual(b["irrelevant_any"], 0)

    def test_empty(self):
        self.answer.update(sentences=[], sources={})
        self.ballot["sentences"] = []
        self.assertEqual(validate(self.items, self.votes), {"left": []})

    def test_supported_relation_requires_two_supported_reports(self):
        self.vote["cross"] = "supported"
        with self.assertRaises(ValueError):
            validate(self.items, self.votes)
        self.vote["reports"]["R2"] = "full"
        self.assertEqual(validate(self.items, self.votes)["left"][0]["cross"], "supported")
        self.ballot["sentences"][1]["cross"] = "supported"
        with self.assertRaises(ValueError):
            validate(self.items, self.votes)

    def test_membership_and_rating_validation(self):
        for patch in (dict(links={"R1": "irrelevant", "R3": "relevant"}),
                      dict(links=dict(self.vote["links"], X="uncertain")),
                      dict(links=dict(self.vote["links"], R3="uncertain")),
                      dict(links=dict(self.vote["links"], R2="other")),
                      dict(reports={"R1": "full", "R2": "partial"}),
                      dict(reports=dict(self.vote["reports"], R1="none")),
                      dict(why=" "), dict(cross="maybe"), dict(arm="extra")):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                votes = deepcopy(self.votes)
                votes["i"]["answers"][0]["sentences"][0].update(patch)
                validate(self.items, votes)

    def test_wrong_item_answer_or_count(self):
        for vote in (dict(self.votes["i"], item_id="other"),
                     dict(item_id="i", answers=[dict(self.ballot, answer_id="other")]),
                     dict(item_id="i", answers=[dict(self.ballot, sentences=[self.vote])])):
            with self.assertRaises(ValueError):
                validate(self.items, {"i": vote})

    def test_order_drift_and_wrong_reader(self):
        items, votes = fixture("right")
        sides = [validate(self.items, self.votes), validate(items, votes)]
        first = [self.ballot, votes["i"]["answers"][0]]
        with self.assertRaises(ValueError):
            attach(self.answer, first, sides[::-1])
        self.answer["sentences"][0]["source_ids"].reverse()
        with self.assertRaises(ValueError):
            attach(self.answer, first, sides)
