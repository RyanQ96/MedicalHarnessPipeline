"""Publication checks bind each year to a report before the independent excerpt review."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from medharness import scope_synthesis as scope
from medharness.pipeline import State


class ReportDates(unittest.TestCase):
    def setUp(self):
        # W16 Q6 C3 and C8 use these reports and excerpt IDs. Keep the question
        # deliberately misleading and the candidates in the opposite order.
        self.s = State("dev", "Compare the 2012 phase 3 trial and the 2011 multinational trial")
        self.s.docs = {
            "21288078": dict(title="Fidaxomicin versus vancomycin for Clostridium difficile infection.", year=2011),
            "22321770": dict(title="Fidaxomicin versus vancomycin in Europe, Canada, and the USA.", year=2012),
        }
        self.s.spans = {
            "21288078#a8": dict(key="21288078", text="Clinical cure rates were noninferior."),
            "21288078#a2": dict(key="21288078", text="This phase 3 clinical trial compared efficacy."),
            "21288078#a3": dict(key="21288078", text="Adults with acute symptoms were eligible."),
            "22321770#a14": dict(key="22321770", text="Non-inferiority was also shown for clinical cure."),
            "22321770#a9": dict(key="22321770", text="Per-protocol populations were analysed."),
            "22321770#a11": dict(key="22321770", text="Of 535 patients enrolled, 270 were assigned fidaxomicin."),
        }
        self.records = {
            "C8": dict(text="The second finding.", spans=list(self.s.spans)[3:]),
            "C3": dict(text="The first finding.", spans=list(self.s.spans)[:3]),
        }
        self.text = ("The 2011 phase 3 trial in adults and the 2012 multinational trial "
                     "both concluded that ten days of oral fidaxomicin was noninferior.")

    def check(self, text):
        return scope.dates_supported(self.s, list(self.records.values()), text)

    def test_source_identity_does_not_depend_on_order_or_question(self):
        self.assertTrue(self.check(self.text))
        self.assertTrue(self.check("The 2012 multinational trial and the 2011 phase III trial in adults both found benefit."))
        self.assertFalse(self.check(self.text.replace("2011", "2019").replace("2012", "2020")))
        self.assertFalse(self.check(self.text.replace("2011 phase", "2012 phase").replace("2012 multi", "2011 multi")))
        self.assertFalse(self.check(self.text.replace("2012", "2011")))
        self.s.docs["21288078"]["year"] = None
        self.assertFalse(self.check(self.text))
        self.assertTrue(self.check("Both trials reported comparable results."))

    def test_no_year_union_or_argument_order_fallback(self):
        self.assertFalse(self.check("The 2011 trial and the 2012 trial both found benefit."))
        self.assertFalse(self.check("The 2011 and 2012 studies both found benefit."))
        self.assertFalse(self.check("The 2011 phase 3 trial versus the 2012 phase 3 trial"))
        self.s.spans["22321770#a9"]["text"] = "The phase 3 trial involved adults."
        self.assertFalse(self.check(self.text))

    def test_registration_and_parenthetical_dates(self):
        self.s.spans["21288078#a2"]["text"] += " Registered as NCT00314951."
        self.s.spans["22321770#a9"]["text"] += " Registered as NCT00468728."
        self.assertTrue(self.check("NCT00314951 (2011) and NCT00468728 (2012)"))
        self.assertFalse(self.check("NCT00314951 (2012) and NCT00468728 (2011)"))
        self.assertFalse(self.check("NCT00468728 was published in 2011."))
        self.assertTrue(self.check("NCT00468728 was published in 2012."))

    def test_years_are_local_to_report_phrases(self):
        text = "In the 2011 North American trial, 2011 participants were followed in 2012."
        self.assertEqual(scope.report_years(text), (2011,))
        self.assertEqual(scope.report_year_spans(text), ((7, 11),))
        self.assertEqual(scope.report_years("In the 2011 adult trial vs the 2011 pediatric trial."), (2011, 2011))
        self.assertEqual(scope.report_years("A trial published in 2012 enrolled patients in 2007."), (2012,))
        for claim in ("The IFM 2009 trial", "Patients enrolled in 2014", "The trial was conducted in 2008.",
                      "Patients were followed from 2012 to 2014.", "2011 participants in the trial",
                      "2011 mg in the trial", "2011-day trial", "2011% vs 2012% in a trial",
                      "Patients enrolled in 2011 received 200 mg for 10 days.", "In the 2008 enrollment cohort"):
            self.assertEqual(scope.report_years(claim), (), claim)
            self.assertTrue(self.check(claim), claim)

    def test_reject_bad_source_joins(self):
        self.s.docs["21288078"]["pmid"] = "22321770"
        self.assertFalse(self.check(self.text))
        self.s.docs["21288078"]["pmid"] = "21288078"
        self.s.spans["21288078#a2"]["id"] = "22321770#a2"
        self.assertFalse(self.check(self.text))

    def test_single_record_policy_admission(self):
        rows = [self.records["C3"]]
        self.assertTrue(scope.dates_supported(self.s, rows, "The 2011 phase 3 trial in adults."))
        self.assertFalse(scope.dates_supported(self.s, rows, "The 2012 phase 3 trial in adults."))
        combined = [dict(spans=list(self.s.spans))]
        self.assertTrue(scope.dates_supported(self.s, combined, self.text))
        self.assertFalse(scope.dates_supported(self.s, combined, self.text.replace("2011", "2012")))

    def test_guard_cannot_override_blind_review(self):
        h = SimpleNamespace(llm=None, cfg=dict(verifier={}))
        proposal = dict(left="C3", right="C8", kind="agree", text=self.text)
        with patch.object(scope, "LLM"), patch.object(scope, "_call", side_effect=[
                proposal, dict(supported=False)]) as call:
            self.assertIsNone(scope.compare(h, self.s, self.records))
            payload = call.call_args.args[4]
            self.assertEqual(set(payload), {"sentence", "interpretation", "excerpts"})
            self.assertEqual(payload["sentence"], self.text)
        with patch.object(scope, "_call", return_value=dict(proposal, text=self.text.replace("2011", "2012"))) as call:
            self.assertIsNone(scope.compare(h, self.s, self.records))
            self.assertEqual(call.call_count, 1)
            self.assertEqual(self.s.events[-1]["reason"], "unresolved_report_year")
