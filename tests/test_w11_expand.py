import unittest

from medharness.pipeline import State
from medharness.study_expand import expand


def paper(title="Comparison of therapies", methods="We randomly assigned adults.", registration="",
          types=("Randomized Controlled Trial",), year=None, background=""):
    text = (f"{background}METHODS: {methods} The primary outcome was remission. "
            f"RESULTS: Remission occurred in 40% versus 20%. {registration}")
    return dict(title=title, abstract=text, pmid=True, pub_types=types, year=year)


class StudyExpansionTests(unittest.TestCase):
    def test_title_and_registration_fill_gaps_without_displacing_reports(self):
        q = "Compare the Mountain Kidney Treatment Study and ALPHA-71 trial reports."
        s = State("case", q, docs={
            "secondary": paper("Mountain Kidney Treatment Study: subgroup analysis"),
            "late": paper(methods="We previously reported outcomes in the ALPHA-71 trial.",
                          registration="ALPHA-71 ClinicalTrials.gov number, NCT00000011."),
            "a": paper("The Mountain Kidney Treatment Study: randomized results"),
            "b": paper(registration="ALPHA-71 ClinicalTrials.gov number, NCT00000011."),
        })
        keys = ["secondary", "late"]
        self.assertEqual(expand(s, keys), ["a", "b"])
        self.assertEqual(keys, ["secondary", "late"])
        event = s.events[-1]
        self.assertEqual((event["stage"], event["added"]), ("study_expand", ["a", "b"]))
        self.assertEqual([event["reasons"][k]["anchor"] for k in "ab"], ["title", "registration"])
        self.assertEqual(expand(s, keys + ["a", "b"]), [])

    def test_exact_versions_and_only_one_version_per_report(self):
        for name, other in (("ALPHA-1", "ALPHA-10"), ("SIGMA 005", "SIGMA 05"),
                            ("OMEGA II", "OMEGA III"), ("BETA", "BETA 2")):
            with self.subTest(name=name):
                s = State("case", f"What happened in the {name} trial?", docs={
                    "wrong": paper(f"The {other} trial"),
                    "match": paper(methods=f"In the {name} trial, we randomly assigned adults."),
                    "mixed": paper(f"The {name} trial and the {other} trial"),
                })
                self.assertEqual(expand(s, []), ["match"])

    def test_adjacent_long_names_and_explicit_short_alias(self):
        s = State("case", "Compare the Bay Heart Study and Green Water Trial.", docs={
            "a": paper(methods="In the Bay Heart Study, we randomly assigned adults."),
            "b": paper("Results from the Green Water Trial"),
        })
        self.assertEqual(expand(s, []), ["a", "b"])
        s.question = "What did the EPSILON-5 trial find?"
        s.docs["short"] = paper("Therapy in adults (EPSILON-5): a randomized trial")
        self.assertEqual(expand(s, []), ["short"])

    def test_registration_only_in_background_is_not_a_report_identity(self):
        s = State("case", "What did DELTA-6 (NCT00000011) show?", docs={
            "background": paper(background="BACKGROUND: DELTA-6 ClinicalTrials.gov number, NCT00000011. "),
            "generic": paper("Randomized Controlled Trial"),
        })
        self.assertEqual(expand(s, []), [])
        s.question = "What did the Randomized Controlled Trial show?"
        self.assertEqual(expand(s, []), [])

    def test_generic_acronyms_do_not_identify_a_trial(self):
        s = State("case", "How did XYZ-2 inhibition affect ACD among patients with COPD?", docs={
            "a": paper("Inhibiting XYZ-2 for ACD in COPD: a randomized trial"),
            "b": paper(methods="In COPD, we randomly assigned adults to XYZ-2 inhibition."),
            "c": paper("Treatment for ACD (XYZ-2): a randomized trial"),
        })
        self.assertEqual(expand(s, []), [])
        s.question = "What did randomized trials of XYZ-2 inhibition show in adults with COPD?"
        self.assertEqual(expand(s, []), [])
        s.question = "Does deleting XYZ-2 affect bone growth in mice?"
        s.docs["unrelated"] = paper("The XYZ-2 trial")
        self.assertEqual(expand(s, []), [])

    def test_no_transfer_from_background_passages_or_secondary_report(self):
        s = State("case", "What did the DELTA-6 trial find?", docs={
            "background": paper(background="BACKGROUND: The DELTA-6 trial suggested a benefit. "),
            "review": paper("The DELTA-6 trial", registration="NCT00000011", types=["Review"]),
            "other": paper(registration="ClinicalTrials.gov number, NCT00000011."),
            "follow": paper("Follow-up of the DELTA-6 trial"),
            "protocol": paper("Protocol for the DELTA-6 trial"),
            "post": paper("The DELTA-6 trial", methods="A post hoc analysis of participants."),
            "stub": dict(title="DELTA-6 trial", abstract="", pmid=None),
        })
        s.docs["other"]["passages"] = {"extra": {"text": "The DELTA-6 trial."}}
        self.assertEqual(expand(s, []), [])

    def test_tie_or_conflicting_registrations_abstains(self):
        s = State("case", "What did the GAMMA trial show about remission and relapse?", docs={
            "x": paper("The GAMMA trial", registration="NCT00000011"),
            "y": paper("The GAMMA trial", registration="NCT00000011"),
        })
        self.assertEqual(expand(s, []), [])
        s.docs["y"] = paper("The GAMMA trial", registration="NCT00000012",
                            methods="We randomly assigned adults and monitored relapse.")
        self.assertEqual(expand(s, []), [])

    def test_report_year_and_question_order_cap(self):
        s = State("case", "Compare the 2005 reports from OMEGA, SIGMA and NCT00000013.", docs={
            "old": paper("The OMEGA trial", year=2004),
            "other": paper(registration="ClinicalTrials.gov number, NCT00000013.", year=2005),
            "second": paper("The SIGMA randomized clinical trial", year=2005),
            "first": paper("The OMEGA trial", year=2005),
        })
        self.assertEqual(expand(s, ["old"]), ["first", "second"])
        self.assertEqual(expand(s, ["first"]), ["second", "other"])
