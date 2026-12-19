"""Synthetic one-paper checks. No traces or model needed."""
from copy import deepcopy
import unittest

from medharness import condition_guard, report_reader


def span(text, key="p", view="abstract"):
    return dict(key=key, text=text, view=view)


RESULT = span("RESULTS: At day 28 the RR of response was 2.4 (95% CI 1.2-3.5).")
DEFINITION = span("Response was defined as a reduction in the daily symptom score ≥ 50%.")
CLAIM = "At day 28 the RR of response (at least a 50% reduction) was 2.4 (95% CI 1.2-3.5)."
TITLE = span("Phase III trial of treatment in ALPHA 2.", view="title")


class ConditionGuard(unittest.TestCase):
    def test_equivalent_phase_and_definition(self):
        original = deepcopy([RESULT, TITLE, DEFINITION])
        for threshold in ("at least a 50% reduction", "≥50% reduction",
                          "a reduction of >= 50.0%", "a reduction in the daily symptom score ≥ 50%"):
            text = "In the phase 3 ALPHA 2 trial, " + CLAIM.replace("at least a 50% reduction", threshold)
            with self.subTest(threshold=threshold):
                self.assertFalse(condition_guard.guard(text, [RESULT], [TITLE], [DEFINITION]))
        self.assertEqual(original, [RESULT, TITLE, DEFINITION])
        self.assertTrue(report_reader.guard(CLAIM, [RESULT], [DEFINITION]))

    def test_wrong_threshold(self):
        for threshold in ("at most a 50% reduction", "≤ 50% reduction", ">50% reduction",
                          "at least a 51% reduction", "at least a 50% increase", "50% reduction",
                          "at least a 50 reduction", "≥ ≥ 50% reduction", "≥ 50%% reduction",
                          "≥ 50% of patients", "a reduction was observed in ≥50% of patients"):
            with self.subTest(threshold=threshold):
                text = CLAIM.replace("at least a 50% reduction", threshold)
                self.assertTrue(condition_guard.guard(text, [RESULT], [], [DEFINITION]))

    def test_definition_must_be_linked_and_express_the_bound(self):
        self.assertTrue(condition_guard.guard(CLAIM, [RESULT], [DEFINITION], []))
        for source in ("A reduction of ≥50% was observed.",
                       "Response was defined as a >50% reduction.",
                       "Response was defined as a 50% reduction.",
                       "Response was defined as a ≥50% increase.",
                       "Responders were ≥50% of participants."):
            with self.subTest(source=source):
                self.assertTrue(condition_guard.guard(CLAIM, [RESULT], [], [span(source)]))

    def test_no_borrowed_rate_ci_or_estimate(self):
        method = span("METHODS: We expected RR 1.5 (95% CI 1.1-2.2) and a 33% response rate.")
        for text in (CLAIM + " The response rate was 33%.", CLAIM + " The rate was ≥50%.",
                     CLAIM.replace("2.4", "1.5"), CLAIM.replace("1.2-3.5", "1.1-2.2"),
                     CLAIM.replace("1.2-3.5", "3.5-1.2"), CLAIM.replace("2.4", "-2.4"),
                     CLAIM.replace("day 28", "day 29")):
            for results, context in (([RESULT, method], []), ([RESULT], [method])):
                with self.subTest(text=text, context=context):
                    self.assertTrue(condition_guard.guard(text, results, context, [DEFINITION]))
        twice = CLAIM + " The observed rate was 50%."
        self.assertTrue(condition_guard.guard(twice, [RESULT], [], [DEFINITION]))

    def test_no_phase_or_identifier_borrowing(self):
        result = span("At week 1 the response rate was 6%.")
        text = "In the phase 3 ALPHA 2 trial the response rate was 6%."
        self.assertFalse(condition_guard.guard(text, [result], [TITLE], []))
        title = span("Phase 3 trial in ALPHA 2.", view="title")
        self.assertFalse(condition_guard.guard(text.replace("phase 3", "phase III"), [result], [title], []))
        for wrong in ("phase 1 ALPHA 2", "phase 3 ALPHA 1", "phase 3 ALPHA-2",
                      "phase 3 BETA 2", "2013 phase 3 ALPHA 2"):
            with self.subTest(wrong=wrong):
                self.assertTrue(condition_guard.guard(text.replace("phase 3 ALPHA 2", wrong),
                                                      [result], [TITLE], []))
        self.assertTrue(condition_guard.guard("3 patients responded.", [result], [title], []))
        self.assertTrue(condition_guard.guard("Phase 3 response was 6%.",
                                              [span("3 patients responded (6%).")], [], []))

    def test_result_and_paper_boundaries(self):
        for results, context, definitions in (([], [], [DEFINITION]), ([TITLE], [], [DEFINITION]),
                                              ([span("METHODS: We expected RR 2.4.")], [], []),
                                              ([RESULT], [], [dict(DEFINITION, view="title")]),
                                              ([RESULT], [dict(TITLE, key="q")], [DEFINITION]),
                                              ([RESULT], [], [dict(DEFINITION, key="q")]),
                                              ([RESULT, dict(RESULT, key="q")], [], [DEFINITION])):
            with self.subTest(results=results, context=context, definitions=definitions):
                self.assertTrue(condition_guard.guard("RR 2.4.", results, context, definitions))
