"""Additional fictional controls for the precision variant, no study-specific labels."""

from . import test_anchors as old
from ._anchor_spans import occurrences
from unittest import TestCase


class Precision(TestCase):
    prepare = old.Anchors.prepare
    run_rows = old.Anchors.run_rows
    reject = old.Anchors.reject

    def test_shared_heading_and_schedule(self):
        self.prepare(
            "During storage, mean glow for untreated paper was 1.02; "
            "0.62 for every-6-day 60-mg coating; and 0.52 for every-3-day 60-mg coating."
        )
        self.assertEqual(self.review.data["numbers"]["S1"], ["1=1.02", "2=0.62", "3=0.52"])
        a = old.row(2, endpoint="glow", arms=["every-6-day 60-mg coating"])
        b = old.row(3, endpoint="glow", arms=["every-3-day 60-mg coating"])
        accepted = self.run_rows(a, b)["bindings"]
        self.assertEqual(len(accepted), 2)
        self.assertTrue(all(x["unverified"]["endpoint"]["scope"] == "opening" for x in accepted))
        self.reject(
            dict(a, estimate=3),
            dict(b, estimate=2),
            dict(a, arms=["0.62 for every-6-day 60-mg coating"]),
        )
        self.prepare("During storage, mean glow was 1.02; Scratch rate: 0.40 for Dawn.")
        self.reject(old.row(2, endpoint="glow", arms=["Dawn"]))

    def test_ordered_acronym(self):
        self.prepare(
            "Sparkle: Dawn vs. Dusk intensity ratio (IR) was 0.58; 95 percent confidence interval, 0.41 to 0.89."
        )
        y = old.pair(measure="intensity ratio")
        (b,) = self.run_rows(y)["bindings"]
        self.assertEqual(b["adjacent"]["ci"]["text"], "95 percent confidence interval, 0.41 to 0.89")
        self.reject(dict(y, arms=["Dusk", "Dawn"]))
        self.prepare("Sparkle: Dawn vs. Dusk intensity ratio (ALT) was 0.58.")
        self.reject(y)

    def test_unresolved_pair_in_parentheses(self):
        for word in ("than", "compared with", "relative to", "against"):
            self.prepare(f"Median drying time was longer in Dawn {word} in Dusk (70 hours vs. 25 hours).")
            self.assertEqual(self.review.data["numbers"]["S1"], ["1=70", "2=25"])
            for i in (1, 2):
                for arm in ("Dawn", "Dusk"):
                    self.reject(old.row(i, endpoint="", arms=[arm]))
            a, b = self.run_rows(old.row(1, endpoint=""), old.row(2, endpoint=""))["bindings"]
            self.assertEqual([a["estimate"], b["estimate"]], ["70", "25"])
            self.assertFalse(a["unverified"] or b["unverified"])

    def test_duration_vs_timing(self):
        for text in [
            "Used 400-mg doses for 4 months.",
            "At 4 and 8 weeks.",
            "The mean follow-up time was 45 months.",
            "Median age was 17 years.",
            "We measured mean response time after 10 days.",
        ]:
            self.assertFalse(occurrences(text), text)
        s = "Median drying time was 2.5 hours in Dawn versus 4.5 hours in Dusk."
        self.assertEqual([s[slice(*x.at)] for x in occurrences(s)], ["2.5", "4.5"])

    def test_spelled_percent_ci_not_new_outcome(self):
        self.prepare(
            "Sparkle was 16 percent (95 percent confidence interval, 8 to 23 percent) in Dawn and 24 percent (95 percent confidence interval, 17 to 31 percent) in Dusk."
        )
        self.assertEqual(self.review.data["numbers"]["S1"], ["1=16", "2=24"])
        a, b = self.run_rows(old.row(1, arms=["Dawn"]), old.row(2, arms=["Dusk"]))["bindings"]
        self.assertIn("8 to 23", a["adjacent"]["ci"]["text"])
        self.assertIn("17 to 31", b["adjacent"]["ci"]["text"])
        self.reject(old.row(1, arms=["Dusk"]), old.row(2, arms=["Dawn"]))
