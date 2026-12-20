import unittest

from scripts.p4a_prepare import make_input
from scripts.p4a_trigger import decide


class ZeroEdit(unittest.TestCase):
    def test_location(self):
        line = "Methods. Serum biomarker at least 30% was required."
        args = ("Which serum biomarker was required?", "The response was 7%.", True, {"a": line}, [])
        flag = decide(*args)["hit"]
        self.assertEqual(flag["span"], "Serum biomarker at least 30%")
        self.assertEqual(line[flag["start"]:flag["end"]], flag["span"])

    def test_same_result(self):
        lines = {i: dict(key="x", view="abstract", text=i) for i in "abc"}
        row = dict(text="Event rates fell.", spans=["a", "b"])
        links = [(row, ["a"]), (dict(text="Similar context", spans=["b", "c"]), ["c"]),
                 (dict(text="Other phrasing", spans=["a", "c"]), ["a"])]
        x = make_input("What changed?", row, lines, links)
        self.assertEqual(x["proposals"], ["Other phrasing"])
        self.assertEqual(make_input("What changed?", row, lines, links[1:])["proposals"], [])

    def test_evidence_only(self):
        args = ("Did heart rhythm change?", "Response rose.", True)
        self.assertIsNone(decide(*args, {"a": "Outcome."}, ["heart rhythm"])["hit"])
        self.assertIsNone(decide(args[0], "Heart rhythm improved.", True,
                                 {"b": "heart rhythm"}, ["heart rhythm"])["hit"])
        self.assertIsNone(decide(args[0], args[1], False, {"a": "Heart rhythm"}, [])["hit"])

    def test_short(self):
        args = ("How did mobility change?", "Fewer events.", True, {"a": "Mobility improved."})
        self.assertIsNone(decide(*args, [])["hit"])
        self.assertTrue(decide(*args, ["Mobility increased."])["hit"]["proposal_overlap"])

    def test_stable(self):
        source = {"A": "Higher exercise capacity.", "B": "Lower blood pressure."}
        args = ("Compare blood pressure and exercise capacity.", "Outcomes changed.", True)
        self.assertEqual(decide(*args, source, []), decide(*args, dict(reversed(list(source.items()))), []))
