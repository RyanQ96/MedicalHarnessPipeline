import unittest
from types import SimpleNamespace
from unittest.mock import patch

from medharness import report_reader as rr
from medharness.pipeline import State
from scripts.w10_run import configs, reread


def line(text, paper="p", i=1, view="abstract"):
    return dict(key=paper, text=text, view=view, id=f"{paper}#a{i}")


class Reports(unittest.TestCase):
    def test_version_and_measurement_are_distinct(self):
        scope = line("METHODS: We randomized adults in ALPHA-21.", i=2)
        result = line("Events occurred in 9.5% of participants.")
        self.assertFalse(rr.guard("In ALPHA-21, events occurred in 9.5%.", [result], [scope]))
        self.assertIn("number", rr.guard("In ALPHA-21, 21 adults had events.", [result], [scope]))
        self.assertIn("unlinked_version", rr.guard("ALPHA-22 had events.", [result], [scope]))
        self.assertTrue(rr.guard("ALPHA-21 had 9.5% events.", [result],
                                 [scope, line("ALPHA-53 had events.", i=3)]))
        self.assertEqual(rr.attach("ALPHA-21 had events.", [result], [], [result, scope]), [scope])

    def test_registration_bound_to_paper(self):
        claim = "In STUDY 005, there were nine deaths."
        result = line("Nine deaths were recorded.")
        reg = line("STUDY 005 ClinicalTrials.gov number, NCT01234567.", i=2)
        self.assertTrue(rr.guard(claim, [result], []))
        self.assertEqual(rr.attach(claim, [result], [], [reg]), [reg])
        self.assertFalse(rr.attach(claim, [result], [], [dict(reg, key="other")]))
        self.assertFalse(rr.attach(claim, [result], [], [reg, line("STUDY 015 was also considered.")]))
        self.assertFalse(rr.guard(claim, [result], [reg]))
        self.assertIn("cross_paper", rr.guard(claim, [result], [dict(reg, key="other")]))

    def test_dose_equivalence_without_unit_transfer(self):
        source = line("Four patients received 7 mg per kilogram of body weight per day.")
        self.assertFalse(rr.guard("4 patients received 7 mg/kg/day.", [source], []))
        for bad in ("4 patients received 7 mg.", "5 patients received 7 mg/kg/day.",
                    "4 patients received 7 mcg/kg/day.", "4 patients received 7 mg/kg."):
            self.assertTrue(rr.guard(bad, [source], []), bad)
        self.assertTrue(rr.guard("The rate was 3%.", [source], [line("3% were eligible.")]))
        self.assertFalse(rr.guard("The rate was 3.7%.", [line("The rate was 3·7%.")], []))

    def test_source_validation(self):
        src = [line("We followed young adults."), line("Seven deaths were reported.", i=2)]
        valid = dict(text="Seven deaths were reported.", result=[2], context=[1, 2])
        self.assertEqual(rr.proposal(src, valid)[1:], ([src[1]], [src[0]]))
        for result in ([], [True], [3], [0], ["2"]):
            self.assertIsNone(rr.proposal(src, dict(valid, result=result)))
        self.assertTrue(rr.guard(valid["text"], [dict(src[1], view="title")], []))

    def test_verify_only_local_sources_and_fail_closed(self):
        source = line("Four participants died.")
        proposal = dict(text="Four participants died.", result=[1], context=[])
        with patch.object(rr, "_ask", side_effect=[(dict(findings=[proposal]), {}, None),
                                                   ({}, None, "incomplete")]) as ask:
            events = rr.inspect_report(SimpleNamespace(llm=None), None, "What happened?", [source])
        self.assertFalse(events[-1]["accepted"])
        self.assertNotIn("What happened?", ask.call_args.args[2])

    def test_shared_branch(self):
        state = State("q", "What study?", docs={"p": {"abstract": "Report text."}})
        state.events.append(dict(stage="select", pool=["p"], seconds=0))
        models = {k: SimpleNamespace(cfg=cfg, llm=None) for k, cfg in configs().items()}
        with patch.object(rr, "read", return_value={}) as read, patch.object(
                rr.relevance, "select", return_value=["p"]):
            b, d = reread(models, state)
        read.assert_called_once()
        self.assertEqual(b.answer, d.answer)
        self.assertEqual(b.cost(), d.cost())
        self.assertEqual(len(state.events), 1)
