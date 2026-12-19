import unittest
from scripts.w14_decision import failures


class DecisionTest(unittest.TestCase):
    def test_requires_strict_gain_and_respects_inclusive_caps(self):
        b = dict(hits=51, f1=.75, support_rate=.91, false_alarms=0, empty=0, tokens=100)
        self.assertEqual(failures(b, b), ["fact gain"])
        winner = dict(b, hits=52, tokens=120)
        self.assertEqual(failures(winner, b), [])
        for key, value in [("tokens", 121), ("f1", .74), ("empty", 1), ("false_alarms", 1),
                           ("support_rate", .90), ("support_rate", None)]:
            self.assertEqual(len(failures(dict(winner, **{key: value}), b)), 1)
