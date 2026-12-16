"""Offline tests for sentence-local verification and deterministic safeguards."""
import json
import unittest
from unittest.mock import Mock

from medharness.grounding import verify


def verifier(status="supported", issue="", repair="", usage=None):
    model = Mock()
    model.chat.return_value = (dict(status=status, issue=issue, repair=repair), usage)
    return model


class GroundingTests(unittest.TestCase):
    def test_only_direct_citations_and_safe_metadata(self):
        model = verifier(usage={"prompt": 4, "raw": "sensitive", "reasoning": "private"})
        text = "Treatment reduced risk (HR 0.60, 95% CI 0.41–0.88)."
        cited = ["The hazard ratio was .6 (95 percent confidence interval, 0.41 to 0.88)."]
        result, usage = verify(model, text, cited)
        self.assertEqual(result, dict(status="supported", issue="", repair="", flags=[]))
        self.assertEqual(usage, {"prompt": 4})
        messages, schema = model.chat.call_args.args
        self.assertEqual(json.loads(messages[-1]["content"]), {"sentence": text, "excerpts": cited})
        self.assertEqual(model.chat.call_args.kwargs["max_tokens"], 1536)
        self.assertIn("contradicted", schema["properties"]["status"]["enum"])

    def test_quantitative_veto_never_infers_contradiction(self):
        for sentence, citation, flag in [
            ("Observed 20 events.", "Observed 2 events.", "number"),
            ("Mean difference 2.4.", "Mean difference −2.4.", "sign"),
            ("Dose 10 mg.", "Dose 10 μg.", "unit"),
            ("Risk 4%.", "Risk 4.", "unit"),
            ("P<0.01.", "P>0.01.", "inequality"),
            ("Age ≥40 years.", "Age <40 years.", "inequality"),
            ("95% CI 0.8 to 0.5", "95% CI 0.5 to 0.8", "ci"),
            ("95% CI 0.5 to 0.8", "95% CI 0.5 to 0.6 and 95% CI 0.7 to 0.8", "ci"),
        ]:
            with self.subTest(sentence=sentence):
                result, _ = verify(verifier(), sentence, [citation])
                self.assertEqual(result["status"], "partial")
                self.assertIn(flag, result["flags"])
                self.assertEqual(result["repair"], "")

    def test_equivalent_notation(self):
        text = "Age ≥40 years, risk 5%-6%, change −1.5, dose 20 mcg/kg/day."
        cited = ["Age at least 40 years, risk 5% to 6%, change - 1.50, dose 20 µg/kg/day."]
        result, _ = verify(verifier(), text, cited)
        self.assertEqual(result["flags"], [])
        self.assertEqual(result["status"], "supported")

    def test_drift_cues_are_diagnostic(self):
        result, _ = verify(verifier(), "A caused B.", ["A may not affect B."])
        self.assertEqual(set(result["flags"]), {"negation_drift", "causal_drift", "qualifier_drift"})
        self.assertEqual(result["status"], "supported")

    def test_numbered_alias_distinct_from_quantities(self):
        cited = ["SDC2 is an attachment receptor."]
        for alias in ("syndecan-2 (SDC2)", "syndecan 2 (SDC2)"):
            text = f"The receptor is {alias}."
            model = verifier()
            self.assertEqual(verify(model, text, cited)[0]["status"], "supported")
            self.assertEqual(json.loads(model.chat.call_args.args[0][-1]["content"])["sentence"], text)
            self.assertEqual(verify(verifier("partial"), text, cited)[0]["status"], "partial")
        for text, source in [
            ("Syndecan-3 (SDC2).", cited),
            ("Syndecan-2 (SDC2).", ["SDC21 and SDC1."]),
            ("Syndecan 2 (SDC2).", ["Other proteins."]),
            ("Signal 2 (SDC2).", cited),
            ("Syndecan 2 (SDC2) was found in 2 samples.", cited),
            ("Syndecan-2 (SDC2) was found in 2% of samples.", cited),
        ]:
            with self.subTest(text=text):
                self.assertIn("number", verify(verifier(), text, source)[0]["flags"])

    def test_age_notation_keeps_duration_and_inequality_checks(self):
        for text, span in [
            ("Mean age 63 years.", "Mean age, 63 y."),
            ("Adults over 70 years of age.", "Adults greater than 70 years of age."),
        ]:
            self.assertEqual(verify(verifier(), text, [span])[0]["status"], "supported")
        for text, span, flag in [
            ("Mean age 63 years.", "Mean age, 63 months.", "unit"),
            ("Mean age 63 years.", "Position 63 y.", "unit"),
            ("Age 63 years.", "Mean age, 64 y.", "number"),
            ("Adults over 70 years of age.", "Adults ≥70 years of age.", "inequality"),
            ("Observed over 5 years.", "Observed for >5 years.", "inequality"),
        ]:
            with self.subTest(text=text):
                self.assertIn(flag, verify(verifier(), text, [span])[0]["flags"])

    def test_repair_only_for_partial_and_without_new_quantities(self):
        for status in ("partial", "contradicted", "insufficient", "supported"):
            for proposed in ("Reduced risk.", "Reduced risk by 70%."):
                model = verifier(status, "Unreported magnitude.", proposed)
                result, _ = verify(model, "Reduced risk by 50%.", ["Reduced risk."])
                expected = proposed if status == "partial" and "70%" not in proposed else ""
                self.assertEqual(result["repair"], expected)
                if status != "supported":
                    self.assertEqual(result["status"], status)

    def test_missing_citation_skips_model(self):
        model = Mock()
        for excerpts in ([], [" "], ["One", None]):
            result, usage = verify(model, "A.", excerpts)
            self.assertEqual(result["status"], "insufficient")
            self.assertIsNone(usage)
        model.chat.assert_not_called()

    def test_failure_never_exposes_raw_output_or_recommends_edit(self):
        model = Mock()
        model.chat.side_effect = [RuntimeError("private"), TimeoutError("private"),
                                  (None, {"raw": "private"}), ({"status": "supported"}, None),
                                  ({"status": "partial", "issue": "", "repair": "A."}, {"finish": "length"})]
        for _ in range(5):
            result, usage = verify(model, "A.", ["A."])
            self.assertEqual(result["status"], "unavailable")
            self.assertEqual(result["repair"], "")
            self.assertNotIn("private", repr((result, usage)))

    def test_threshold_words_and_numeric_trial_names(self):
        for claim, excerpt in [
            ("Children under 3 months.", "Children <3 months."),
            ("Risk greater than 5%.", "Risk > 5%."),
            ("Reduction over 80%.", "Reduction more than 80%."),
            ("Age younger than 60 years.", "Age <60 years."),
            ("Over 6 months.", "Over 6 months."),
        ]:
            self.assertEqual(verify(verifier(), claim, [excerpt])[0]["status"], "supported")
        result = verify(verifier(), "In trial TEST-ABC 6, the risk fell.", ["Patients aged ≥6 years."])[0]
        self.assertEqual(result["status"], "partial")
