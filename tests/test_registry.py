import unittest
from unittest.mock import Mock

from medharness import registry
from medharness.pipeline import Harness, State


def article(key, name="TEST-CKD", code="NCT00000001", **fields):
    return dict(pmid=key, title=f"Outcome of {name}", year=2022,
                pub_types=["Randomized Controlled Trial"],
                abstract=f"Methods: Adults were randomly assigned. Results: Risk ratio was 0.9. {name} {code}.",
                **fields)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness.__new__(Harness)
        self.h.cfg = dict(retrieval={})
        self.h.pubmed = Mock()
        self.s = State("q", "What were the outcomes of the TEST-CKD trial?")
        self.s.docs = {i: self.h._doc(article(i)) for i in "ab"}

    def test_same_article_repeated_and_ambiguous_codes_are_not_leads(self):
        a, b = self.s.docs.values()
        q = self.s.question
        self.assertFalse(registry.leads(q, [a, a]))
        self.assertFalse(registry.leads(q, [a, dict(b, abstract=b["abstract"] + " NCT99999999")]))
        self.assertFalse(registry.leads(q, [a, b, article("c", code="NCT11111111"),
                                            article("d", code="NCT11111111")]))
        self.assertFalse(registry.leads("What effect does TEST-CKD have?", [a, b]))
        self.assertFalse(registry.leads("Which trials TEST-CKD and TEST-CVD?",
                                       [dict(v, title="TEST-CKD and TEST-CVD") for v in [a, b]]))

    def test_registered_report_needs_its_own_identification_and_methods(self):
        self.s.plan = dict(min_year=2021)
        self.h.pubmed.search.return_value = [
            dict(article("withdrawn"), pub_types=["Randomized Controlled Trial", "Retracted Publication"]),
            dict(article("old"), year=2019), dict(article("protocol"), title="Trial protocol"),
            article("unrelated", code="NCT12345678"), article("correct")]
        registry.retrieve(self.h, self.s, {})
        self.assertEqual(self.s.rounds[-1]["queries"], ["NCT00000001"])
        self.assertEqual(set(self.s.docs), {"a", "b", "correct"})
        groups = registry.bundles(self.h, self.s)
        self.assertEqual(list(groups), ["correct"])
        self.assertEqual(len(groups["correct"]), 3)
        self.s.docs["correct"]["abstract"] = "Methods: Adults enrolled. Results: The risk ratio was 0.9."
        self.assertEqual(registry.bundles(self.h, self.s), {})

    def test_attach_registration_only_for_named_cited_trial(self):
        self.s.spans = {"x": dict(key="a", text="Result."), "trial": dict(key="a", text="TEST-CKD NCT00000001")}
        self.s.evidence = ["x", "trial"]
        self.s.events = [
            dict(stage="retrieve", tag="SEARCH_REGISTRY",
                 leads=[dict(name="TEST-CKD", code="NCT00000001", candidate="a")]),
            dict(stage="select", trial_blocks={"a": ["x", "trial"]})]
        a = dict(text="In TEST-CKD, the risk fell.", spans=["x"])
        self.assertEqual(registry.with_identifier(self.s, a)["spans"], ["x", "trial"])
        self.assertEqual(registry.with_identifier(self.s, dict(a, text="Another trial."))["spans"], ["x"])
        self.s.spans["x"]["key"] = "b"
        self.assertEqual(registry.with_identifier(self.s, a), a)

    def test_ratio_units_need_unique_verbatim_measure_and_threshold(self):
        units = "(with X measured in milligrams and Y measured in grams)"
        self.s.spans = {"a": dict(text=f"An X-to-Y ratio {units} of 20 to 50."),
                        "b": dict(text="X-to-Y ratio (with X measured in grams and Y measured in grams) of 20 to 50.")}
        a = dict(text="An X-to-Y ratio of 20 to 50.", spans=["a"])
        self.assertEqual(registry.restore_units(self.s, a)["text"], self.s.spans["a"]["text"])
        for other in [dict(a, text="X-to-Y ratio of 20 to 500."), dict(a, spans=["a", "b"]),
                      dict(a, text="Y-to-X ratio of 20 to 50.")]:
            self.assertEqual(registry.restore_units(self.s, other), other)
