"""Synthetic P6.V only. No data files, model clients, test bundles or P5 execution."""
from copy import deepcopy
import json
import unittest

from medharness.p6_numeric_veto import apply


def pair(claim, source, context=(), *, refs=None, key="one"):
    item = dict(id=key, claim=claim, context=list(context), result=[source], report_year=2021)
    row = dict(id=key, mode="direct", pre=dict(ok=True, flags=[], numbers=[]), called=True,
               status="supported", accepted=True, reason="", refs=["R1"] if refs is None else refs,
               links=[], binding=None, error=None, usage=dict(finish="stop", prompt=88, completion=12))
    return item, row


class Boundary(unittest.TestCase):
    def test_strict_inclusive_both_directions(self):
        for strict, inclusive in [("<", "≤"), (">", "≥"), ("<", "<="), (">", ">="),
                                  ("greater than", "at least"), ("below", "no more than"),
                                  ("more than", "greater than or equal to"), ("less than", "at most")]:
            for x, y in [(strict, inclusive), (inclusive, strict)]:
                claim, text = f"Eligibility required score {x} 5%.", f"Eligibility required score {y} 5.00%."
                out = apply(*pair(claim, text))
                self.assertEqual((out["veto"], out["reason"]), (True, "strictness"), (x, y))
                self.assertEqual((out["status"], out["accepted"]), ("unsupported", False))
                witness = out["witness"]
                self.assertEqual(witness["ref"], "R1")
                for name, raw in (("claim", claim), ("source", text)):
                    slot = witness[name]
                    self.assertEqual(slot["text"], raw)
                    self.assertEqual(float(raw[slice(*slot["span"])]), 5)

    def test_reverse_relation_and_postfix(self):
        for a, b, reason in [
            ("Threshold: dose >= 5 mg", "Threshold: 5 mg ≤ dose", "equivalent"),
            ("Threshold: dose > 5 mg", "Threshold: 5000 mcg <= dose", "strictness"),
            ("Criterion: duration < 24 h", "Criterion: 1 day > duration", "equivalent"),
            ("Criterion: rate at least 8%", "Criterion: rate 8% or higher", "equivalent"),
            ("Criterion: rate 8% or lower", "Criterion: rate below 8%", "strictness"),
            ("Criterion: age 18 years or older", "Criterion: age > 18 years", "strictness"),
            ("Criterion: score no less than 7", "Criterion: score ≥7", "equivalent"),
            ("Criterion: score at most 7", "Criterion: score less than or equal to 7", "equivalent")]:
            row = apply(*pair(a, b))
            self.assertEqual(row["reason"], reason, (a, b))
            self.assertEqual(row["veto"], reason == "strictness")

    def test_opposite_bounds_vs_overlapping_observations(self):
        for a, b in [("x > 5", "x ≤ 5"), ("x < 3", "x ≥ 4"), ("Threshold: x ≤ 5", "Threshold: x ≥ 5")]:
            self.assertEqual(apply(*pair(a, b))["reason"], "opposite_bounds")
        for a, b in [("x ≥ 5", "x ≤ 5"), ("x < 10", "x > 5"), ("x ≥ 5", "x > 5"),
                     ("x > 5", "x ≥ 5"), ("p ≤ 0.01", "p < .01"), ("Threshold: x ≥ 5", "Threshold: x > 4")]:
            self.assertFalse(apply(*pair(a, b))["veto"], (a, b))

    def test_same_scale_and_exact_values(self):
        for a, b in [("5 mg", "0.005 g"), ("0.5 mg", "500 µg"), ("1.5 g", "1500 mg"),
                     ("48 h", "2 days"), ("1 hour", "1 hr"), ("24 hrs", "1 day"),
                     ("1 week", "168 hours"), ("5%", "5.00 percent"), ("5 pp", "5 percentage points"),
                     ("0.25 L", "250 mL")]:
            for lhs, rhs in ((a, b), (b, a)):
                row = apply(*pair(f"X = {lhs}", f"X = {rhs}"))
                self.assertEqual(row["reason"], "equivalent", (lhs, rhs))
                self.assertFalse(row["veto"])
        for a, b in [("5 mg", "5 g"), ("24 hrs", "2 days"), ("4.2%", "4.3%")]:
            self.assertEqual(apply(*pair(f"X = {a}", f"X = {b}"))["reason"], "different_value")
        self.assertEqual(apply(*pair("Threshold: x > 1 day", "Threshold: x ≥ 24 hrs"))["reason"], "strictness")

    def test_boundary_grid(self):
        # 4 operators x 4 operators x 3 equivalent physical scales x 2 syntaxes.
        reverse = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}
        seen = []
        for x, y in [("1 g", "1000 mg"), ("1 day", "24 hrs"), ("0.5%", ".50 percent")]:
            for p in reverse:
                for q in reverse:
                    for source in (f"Threshold: X {q} {y}", f"Threshold: {y} {reverse[q]} X"):
                        item, d = pair(f"Threshold: X {p} {x}", source, key=str(len(seen)))
                        row = apply(item, d)
                        self.assertEqual(row["veto"], p != q, (item, row))
                        self.assertEqual(row["accepted"], p == q)
                        seen.append(row)
        self.assertEqual(len(seen), 96)
        self.assertEqual(sum(row["action"] == "veto" for row in seen), 72)
        self.assertEqual(sum(row["action"] == "abstain" for row in seen), 24)
        self.assertEqual([r["id"] for r in seen], list(map(str, range(96))))

    def test_cited_context_and_uncited_competitors(self):
        x, d = pair("Criterion: x > 8%", "The trial reported improvement.", ["Criterion: x ≥ 8%"], refs=["R1", "C1"])
        row = apply(x, d)
        self.assertTrue(row["veto"])
        self.assertEqual(row["witness"]["ref"], "C1")
        self.assertEqual(apply(x, dict(d, refs=["R1"]))["reason"], "uncited_slot")
        for alt in ["Criterion: x > 8%", "Other endpoint = 8%", "Criterion: x ≥ 8%", "Another value was 2 mg"]:
            item = dict(x, context=x["context"] + [alt])
            self.assertEqual(apply(item, d)["reason"], "nonunique_slot")


class PrecisionAndReplay(unittest.TestCase):
    def test_years_and_metadata_have_no_numeric_authority(self):
        for a, b in [("Index = 2021", "Index = 2020"), ("Published in 2021", "Published in 2022"),
                     ("Entry = 2021", "Entry = 2023"), ("Threshold: age > 2021", "Threshold: age ≥ 2021")]:
            self.assertFalse(apply(*pair(a, b))["veto"])
        self.assertEqual(apply(*pair("X = 2", "X = 3", refs=["R1", "Y"]))["reason"], "publication_scope")
        self.assertFalse(apply(*pair("Index = 2021", "No date given"))["veto"])

    def test_no_false_veto_on_mixtures_and_unclear_roles(self):
        for a, b in [
            ("Rate = 5%", "Rate = 5 pp"), ("Rate = 5%", "Rate = .05"),
            ("Amount = 5 mg", "Amount = 2 mL"), ("Amount = 5 mg/day", "Amount = 2 mg/kg/day"),
            ("Amount = 2 mg", "Amount = 2 mg/kg"), ("Time = 1 year", "Time = 365 days"),
            ("CI upper bound = 5", "CI upper bound = 8"), ("95% CI 2 to 4", "95% CI 3 to 5"),
            ("Threshold: x > 6%", "Response = 6%"), ("Threshold: x ≥ 6%", "Threshold: y > 6%"),
            ("Criterion: x > 6%", "Criterion: x ≥ 6% and y > 6%"),
            ("Criterion: 2 < x ≤ 4", "Criterion: 2 ≤ x ≤ 4"),
            ("Criterion: x ≥ 8%, rate 2%", "Criterion: x > 8%, rate 2%"),
            ("Value = 5", "Value = -5"), ("X > 3", "X = 3"),
            ("X was approximately 2", "X was approximately 3"),
            ("X is not > 5", "X is not ≤ 5"), ("Trial-1: x = 3", "Trial-1: x = 8"),
            ("Threshold: x ≥ 5 mg", "Threshold: x > 5 mg after infusion"),
            ("Rate among eligible subjects ≥ 5%", "Rate among eligible subjects > 5%"),
            ("Eligibility rate ≥ 25%", "Eligibility rate > 25%"),
            ("The time required was ≥ 5 hours", "The time required was > 5 hours"),
            ("X = 1 Mg", "X = 1000000 g"), ("X = 1 ML", "X = 1000000 L"),
            ("Greater response", "Smaller response"), ("X = 1.1e-5", "X = 2e-5")]:
            row = apply(*pair(a, b))
            self.assertEqual((row["action"], row["accepted"]), ("abstain", True), (a, b))

    def test_no_promotion_or_mutation(self):
        item, d = pair("Threshold: x ≥ 1", "Threshold: x > 1")
        for change in [dict(status="unknown", accepted=False, reason="uncertain"),
                       dict(status="unsupported", accepted=False, reason="wrong arm"),
                       dict(status="not_run", called=False, accepted=False),
                       dict(status="unknown", accepted=False, error="call_failed"),
                       dict(status="unknown", accepted=False, usage=dict(finish="length"))]:
            old = dict(d, **change)
            snapshot = deepcopy(old)
            new = apply(item, old)
            self.assertEqual(old, snapshot)
            self.assertEqual(new["action"], "unchanged")
            self.assertFalse(new["veto"] or new["accepted"])
            self.assertEqual(new["status"], old["status"])
            self.assertEqual(new["direct_reason"], old["reason"])
        for change in [dict(mode="hybrid"), dict(id="other"), dict(refs=["C1"]), dict(refs=["R2"])]:
            self.assertFalse(apply(item, dict(d, **change))["veto"])

    def test_paired_denominator_cost_and_determinism(self):
        pairs = [pair("Threshold: x ≥ 1", "Threshold: x > 1", key="a"),
                 pair("Rate = 3%", "Rate = 3 pp", key="b"), pair("X = 4", "X = 5", key="c")]
        pairs[2][1].update(status="unknown", accepted=False, reason="ambiguous")
        before = deepcopy(pairs)
        v1 = [apply(item, d) for item, d in pairs]
        self.assertEqual([r["id"] for r in v1], ["a", "b", "c"])
        self.assertEqual([r["action"] for r in v1], ["veto", "abstain", "unchanged"])
        self.assertEqual(json.loads(json.dumps(v1)), [apply(*p) for p in pairs])
        for (_, old), new in zip(pairs, v1, strict=True):
            self.assertLessEqual(new["accepted"], old["accepted"])
            self.assertEqual(new["usage"], old["usage"])
            new["refs"].clear()
            new["usage"].clear()
        self.assertEqual(pairs, before)


if __name__ == "__main__":
    unittest.main()
