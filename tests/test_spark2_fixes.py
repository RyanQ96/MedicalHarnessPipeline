"""Regression tests for the v2.1f-h fixes (no model, no index): collective authors in label validation, the identity
guard's name filter, evidence repair that keeps the reader's own ids, the identity-unit picker, and claim-side number
matching."""
import unittest

from spark2 import pipeline as P
from spark2.text import numbers, unsupported_numbers


def _packet(units, authors, title="Pembrolizumab plus Chemotherapy in Metastatic Non-Small-Cell Lung Cancer."):
    return dict(key="29658856", pmid="29658856", pmcid=None, year=2018, journal="N Engl J Med", title=title,
                authors=authors, pub_types=["Randomized Controlled Trial"],
                units=[dict(id=f"S{i}", text=t, section="ABSTRACT", src="abstract") for i, t in enumerate(units, 1)])


class CollectiveAuthorTests(unittest.TestCase):
    def test_person_vs_collective(self):
        for a in ["Andrade JG", "Al-Lamee R", "van der Meer P", "Öztürk Ö"]:
            self.assertTrue(P._person_author(a), a)
        for a in ["EARLY-AF Investigators", "KEYNOTE-189 Investigators", "FREEDOM Trial", "ORBITA investigators",
                  "STOP AF First Trial Investigators", "FOURIER Steering Committee and Investigators", "NHLBI"]:
            self.assertFalse(P._person_author(a), a)

    def test_trial_acronym_in_collective_author_still_gets_identity_unit(self):
        pk = _packet(["Pembrolizumab plus chemotherapy improved overall survival.",
                      "(Funded by Merck Sharp & Dohme; KEYNOTE-189 ClinicalTrials.gov number, NCT02578680 .)"],
                     ["Gandhi L", "Rodríguez-Abreu D", "KEYNOTE-189 Investigators"])
        study, bad, ident, _ = P._validate_label(dict(label="KEYNOTE-189 (Gandhi 2018)"), pk, {"question"})
        self.assertEqual(bad, [])
        self.assertEqual(ident, "S2")  # the registry line that prints the trial name
        self.assertEqual(study["label"], "KEYNOTE-189 (Gandhi 2018)")

    def test_name_printed_only_in_collective_author_is_kept(self):
        pk = _packet(["Denosumab reduced the risk of new vertebral fractures."], ["Cummings SR", "FREEDOM Trial"],
                     title="Denosumab for prevention of fractures in postmenopausal women with osteoporosis.")
        study, bad, ident, _ = P._validate_label(dict(label="Cummings 2009 RCT (FREEDOM trial)"), pk, {"question"})
        self.assertEqual(bad, [])
        self.assertIsNone(ident)  # no packet unit prints it, so nothing to attach
        self.assertIn("FREEDOM", study["label"])

    def test_hallucinated_acronym_is_still_removed(self):
        pk = _packet(["Pembrolizumab plus chemotherapy improved overall survival."],
                     ["Gandhi L", "KEYNOTE-189 Investigators"])
        study, bad, ident, _ = P._validate_label(dict(label="KEYNOTE-407 (Gandhi 2018)"), pk, {"question"})
        self.assertEqual(bad, ["KEYNOTE-407"])
        self.assertIsNone(ident)


class IdentityGuardNameTests(unittest.TestCase):
    def test_name_shape(self):
        for n in ["EARLY-AF", "STOP AF First", "IFM 2009", "TEMPO 3:4", "CLEAR Outcomes", "ACCORD trial",
                  "phase 3 KEYNOTE-189 trial", "COMPASS (rivaroxaban)", "CheckMate 067", "Look AHEAD"]:
            self.assertTrue(P._name_shaped(n), n)
        for n in ["AC3 knockout mice", "CNGB1 knockout mice", "2008 CRISPR1 comparison", "conditional Atoh1 mutants",
                  "2018 stage III pembrolizumab report", "2021 PTBP1 knockdown study", "BRCA1 carriers",
                  "2022 Aldh1l1-CreERT2 study"]:
            self.assertFalse(P._name_shaped(n), n)

    def test_guard_names_skip_descriptive_entities_but_keep_name_does_not(self):
        plan = dict(entity_expansions=[dict(entity="AC3 knockout mice", named_study=True),
                                       dict(entity="EARLY-AF", named_study=True),
                                       dict(entity="KEYNOTE-189", named_study=False)])
        self.assertEqual(P._study_names(plan), {"AC3 knockout mice", "EARLY-AF"})  # keep_name still protects both
        self.assertEqual({n for n in P._study_names(plan) if P._name_shaped(n)}, {"EARLY-AF"})  # the guard's set

    def test_punctuation_tokens_do_not_break_names(self):
        for n in ["SAVOR – TIMI 53", "ACCORD & ACCORDION", "SOFT / TEXT", "TEMPO 3 : 4"]:
            self.assertTrue(P._name_shaped(n), n)


class RepairEvidenceTests(unittest.TestCase):
    def test_reader_evidence_is_never_dropped(self):
        units = {f"S{i}": dict(text=t) for i, t in enumerate(
            ["Rates were 11.2%.", "Rates were 23.4%.", "Rates were 35.6%.", "Other text.", "More text.", "Text.",
             "Text again.", "Still text.", "Main result sentence.", "Conditions sentence."], 1)}
        ev, ctx, unfound, repaired = P._repair_evidence("Rates were 11.2%, 23.4% and 35.6%.", ["S9", "S10"], [], units)
        self.assertTrue(repaired)
        self.assertIn("S9", ev)
        self.assertIn("S10", ev)
        self.assertLessEqual(len(ev), 4)
        self.assertEqual(unfound, [])  # the third covering unit travels as context instead of being dropped
        self.assertEqual(sorted(set(ev) | set(ctx)), ["S1", "S10", "S2", "S3", "S9"])

    def test_full_reader_evidence_still_gets_covering_unit(self):
        units = {f"S{i}": dict(text=t) for i, t in enumerate(
            ["Background.", "Methods.", "Design.", "Population.", "Arms.", "Follow-up.", "Outcome.",
             "The hazard ratio was 0.30 (95% CI, 0.23 to 0.41)."], 1)}
        ev, ctx, unfound, repaired = P._repair_evidence("The hazard ratio was 0.30 (95% CI, 0.23 to 0.41).",
                                                        ["S3", "S4", "S6", "S7"], [], units)
        self.assertEqual(ev, ["S3", "S4", "S6", "S7"])
        self.assertEqual(ctx, ["S8"])
        self.assertEqual(unfound, [])
        self.assertFalse(P._hard_reject(unfound))


class IdentityUnitPickerTests(unittest.TestCase):
    def test_sibling_trial_sentence_is_not_the_identity_unit(self):
        pk = _packet(["TEMPO 4:4 was a 2-year open-label extension of TEMPO 3:4.",
                      "The safety profile was similar to that observed in TEMPO 3:4."],
                     ["Torres VE", "TEMPO 4:4 Trial Investigators"], title="Multicenter, open-label, extension trial.")
        _, _, ident, _ = P._validate_label(dict(label="Torres 2018 TEMPO 4:4 trial (extension of TEMPO 3:4)"), pk, {"q"})
        self.assertEqual(ident, "S1")

    def test_funding_line_naming_only_the_network_is_not_chosen(self):
        pk = _packet(["HPTN 083-02 enrolled adolescents in the open-label phase.",
                      "This work was supported by the HPTN Leadership and Operations Center and registered as NCT02720094."],
                     ["Smith A", "HPTN 083-02 Protocol Team"], title="Adolescent substudy.")
        _, _, ident, _ = P._validate_label(dict(label="HPTN 083-02 (Smith 2024)"), pk, {"q"})
        self.assertEqual(ident, "S1")

    def test_ordinary_word_is_not_an_acronym_hit(self):
        pk = _packet(["The benefit was clear across subgroups."], ["Nissen SE", "CLEAR Outcomes Investigators"],
                     title="Bempedoic acid and cardiovascular outcomes.")
        _, _, ident, _ = P._validate_label(dict(label="CLEAR Outcomes (Nissen 2023)"), pk, {"q"})
        self.assertIsNone(ident)

    def test_more_collective_formats(self):
        for a in ["LEAP TRIAL TEAM", "Members of the BBDC"]:
            self.assertFalse(P._person_author(a), a)


class ClaimNumberTests(unittest.TestCase):
    def test_digit_group_with_decimal(self):
        self.assertEqual(unsupported_numbers("an ICER of $67 416.50 per QALY", "an ICER of $67 416.50 per QALY"), [])
        self.assertEqual(unsupported_numbers("12 345,67 units", "12 345,67 units"), [])

    def test_two_spelled_numbers_are_not_summed(self):
        self.assertEqual(sorted(unsupported_numbers("Six and twelve months after surgery",
                                                    "assessed 3 and 9 months after surgery; aged 18 years")), ["12", "6"])

    def test_grouped_count_is_not_a_year(self):
        self.assertEqual(unsupported_numbers("Of 1 984 participants", "Of 1 948 participants"), ["1984"])
        self.assertEqual(unsupported_numbers("In 2019 the trial enrolled patients", "the trial enrolled patients"), [])

    def test_spelled_out_claim_matches_digit_evidence(self):
        self.assertEqual(unsupported_numbers("One hundred fifty patients were enrolled.", "150 patients were enrolled."), [])
        self.assertEqual(unsupported_numbers("forty-six patients", "46 patients"), [])
        self.assertEqual(unsupported_numbers("47 000 participants", "47,000 participants"), [])
        self.assertEqual(unsupported_numbers("150 patients", "One hundred fifty patients"), [])

    def test_unsupported_numbers_still_flagged(self):
        self.assertEqual(unsupported_numbers("One hundred sixty patients", "150 patients"), ["160"])
        self.assertEqual(unsupported_numbers("HR 0.71 at 24 months", "HR 0.62 at 24 months"), ["0.71"])

    def test_default_numbers_keep_parts_for_evidence(self):
        self.assertEqual(numbers("One hundred fifty"), {"1", "100", "50", "150"})
        self.assertEqual(numbers("One hundred fifty", parts=False), {"150"})


class V21hIdentityPickerTests(unittest.TestCase):
    def _ident(self, units, label, authors=("Smith A",), title="A trial."):
        return P._validate_label(dict(label=label), _packet(units, list(authors), title=title), {"q"})[2]

    def test_word_key_separates_named_siblings(self):
        self.assertEqual(self._ident(["CLEAR Harmony showed LDL lowering.",
                                      "The CLEAR Outcomes trial (NCT02993406) enrolled 13970 patients."],
                                     "CLEAR Outcomes (Nissen 2023)"), "S2")
        self.assertIsNone(self._ident(["CLEAR Harmony showed LDL lowering."], "CLEAR Outcomes (Nissen 2023)"))
        self.assertEqual(self._ident(["JAVELIN Renal 101 showed benefit.",
                                      "In JAVELIN Bladder 100, avelumab maintenance prolonged survival."],
                                     "JAVELIN Bladder 100 (Powles 2020)"), "S2")

    def test_numbered_name_never_falls_back_to_bare_acronym(self):
        self.assertEqual(self._ident(["CheckMate 227 enrolled patients.",
                                      "CheckMate 9LA (NCT03215706) was a randomized trial."],
                                     "CheckMate 9LA (Paz-Ares 2021)"), "S2")
        self.assertIsNone(self._ident(["CheckMate 227 enrolled patients."], "CheckMate 9LA (Paz-Ares 2021)"))

    def test_adjacent_name_tokens_mark_a_different_study(self):
        self.assertIsNone(self._ident(["The LAST ACT trial was stopped early."], "ACT HIV trial"))
        self.assertIsNone(self._ident(["In SELECT-LIFE, weight fell."], "SELECT trial"))
        self.assertEqual(self._ident(["The ACT HIV trial (NCT04315948) evaluated remdesivir."], "ACT HIV trial"), "S1")

    def test_expansion_parentheticals_are_bridged(self):
        self.assertEqual(self._ident(["TEMPO (Tolvaptan Efficacy and Safety in Management of ADPKD and Its Outcomes) 3:4 "
                                      "was a 3-year trial."], "TEMPO 3:4 trial"), "S1")
        self.assertEqual(self._ident(["CALGB (Alliance) 100104 randomized patients to lenalidomide maintenance."],
                                     "CALGB 100104 (McCarthy 2012)"), "S1")
        self.assertEqual(self._ident(["OPERA (ocrelizumab vs interferon) I and OPERA II were identical trials."],
                                     "Hauser 2017 (OPERA I/II)"), "S1")
        self.assertEqual(self._ident(["The SELECT (Semaglutide Effects on Cardiovascular Outcomes) trial enrolled 17604 "
                                      "adults."], "SELECT trial"), "S1")

    def test_design_abbreviation_is_not_a_study_name(self):
        units = ["Matching-adjusted indirect comparison of adjuvant therapies.",
                 "CheckMate 238 (NCT02388906) compared nivolumab with ipilimumab."]
        study, bad, ident, _ = P._validate_label(dict(label="Weber 2018 ITC (CheckMate 238)"),
                                                 _packet(units, ["Weber J"]), {"q"})
        self.assertEqual(bad, [])
        self.assertEqual(ident, "S2")

    def test_phase_numeral_and_registry_phrases_do_not_mark_siblings(self):
        self.assertEqual(self._ident(["In the phase III KEYNOTE-189 study (NCT02578680), pembrolizumab improved OS."],
                                     "Rodriguez-Abreu 2021 (KEYNOTE-189 final analysis)"), "S1")
        self.assertEqual(self._ident(["(Funded by ZonMw and others; LEAP Current Controlled Trials number, ISRCTN30518857.)"],
                                     "LEAP trial (Verschuur 2019)"), "S1")
        self.assertEqual(self._ident(["Trial Registration: ClinicalTrials.gov Identifiers: OPERA I (NCT01247324) and "
                                      "OPERA II (NCT01412333)."], "Kappos 2020 pooled OPERA analysis"), "S1")

    def test_spelling_variants_of_the_name(self):
        self.assertEqual(self._ident(["Patients with VTE were included.", "The Hokusai-VTE trial is registered with "
                                      "ClinicalTrials.gov, number NCT00986154."],
                                     "Brekelmans 2016 post-hoc analysis of Hokusai-VTE"), "S2")
        self.assertIsNone(self._ident(["The Hokusai VTE Cancer trial enrolled patients."], "Hokusai-VTE 2013 RCT"))
        self.assertEqual(self._ident(["The European Organization for Research and Treatment of Cancer (EORTC) "
                                      "1325/KEYNOTE-054 trial evaluated pembrolizumab."],
                                     "Eggermont 2019 (EORTC1325/KEYNOTE-054)"), "S1")
        self.assertEqual(self._ident(["The LEAP-study will provide insights into early levodopa."],
                                     "LEAP protocol (Verschuur 2015)"), "S1")

    def test_label_words_and_descriptors_are_not_sibling_names(self):
        self.assertEqual(self._ident(["In the randomised Phase 3 IMpassion130 trial, atezolizumab plus nab-paclitaxel in "
                                      "902 patients improved survival.",
                                      "This study assessed atezo + nab-P in the IMpassion130 Japanese subpopulation."],
                                     "Iwata 2019 subgroup analysis of IMpassion130 (Japanese subpopulation)"), "S2")
        self.assertEqual(self._ident(["The extrapolation using ZUMA-7 OS data provided lower margins."],
                                     "Perales 2025 review (ZUMA-7 secondary analysis)"), "S1")

    def test_registry_line_preferred_across_list_commas_and_brackets(self):
        self.assertEqual(self._ident(["About 12.3% of patients in the ZOE-50, ZOE-70, and ZOE-HSCT studies developed PHN.",
                                      "ZOE-50 (NCT01165177), ZOE-70 (NCT01165229), and ZOE-HSCT (NCT01610414) were "
                                      "phase III studies."], "Curran 2022 post hoc analysis of ZOE-50, ZOE-70, and ZOE-HSCT"),
                         "S2")
        self.assertEqual(self._ident(["In this prespecified analysis of DELIVER (Dapagliflozin Evaluation to Improve the "
                                      "Lives of Patients With Preserved Ejection Fraction Heart Failure), we examined outcomes.",
                                      "(DELIVER [Dapagliflozin Evaluation to Improve the Lives of Patients With Preserved "
                                      "Ejection Fraction Heart Failure]; NCT03619213)."],
                                     "Vaduganathan 2022 (DELIVER prespecified analysis)"), "S2")

    def test_all_caps_name_is_case_sensitive(self):
        self.assertIsNone(self._ident(["The benefit of belatacept was durable."], "BENEFIT trial"))
        self.assertEqual(self._ident(["The benefit was durable.", "In BENEFIT, belatacept preserved GFR."],
                                     "BENEFIT trial"), "S2")


class V21hGuardTests(unittest.TestCase):
    def _mismatch(self, text, unit_text, names, label="Smith 2014 RCT"):
        cards = {"P1.F1": dict(paper_key="k1", study=dict(label=label), title="")}
        packets = {"k1": dict(title="Results of a randomized trial.", units=[dict(text=unit_text)])}
        return P._named_mismatch(text, ["P1.F1"], cards, packets, names)

    def test_core_name_strips_generic_wrappers(self):
        self.assertEqual(P._core_name("ION-2 trial"), "ION-2")
        self.assertEqual(P._core_name("the STRENGTH trial"), "STRENGTH")
        self.assertEqual(P._core_name("OPERA trials"), "OPERA")
        self.assertEqual(P._core_name("HORIZON-PFT trial (zoledronic acid)"), "HORIZON-PFT")

    def test_paper_printing_the_core_name_is_not_a_mismatch(self):
        names = {P._core_name("ION-2 trial")}
        self.assertEqual(self._mismatch("In the ION-2 trial, SVR12 was 94%.", "In ION-2, 440 patients were randomized.",
                                        names), [])
        self.assertEqual(self._mismatch("In the ION-2 trial, SVR12 was 94%.", "In ION-3, 647 patients were randomized.",
                                        names), ["ION-2"])

    def test_collective_author_reports_the_name(self):
        cards = {"P1.F1": dict(paper_key="k1", study=dict(label="Schulman 2009 trial"), title="")}
        packets = {"k1": dict(title="Dabigatran versus warfarin in the treatment of acute venous thromboembolism.",
                              authors=["Schulman S", "Kearon C", "RE-COVER Study Group"],
                              units=[dict(text="Dabigatran was noninferior to warfarin.")])}
        self.assertEqual(P._named_mismatch("In RE-COVER, dabigatran was noninferior to warfarin.", ["P1.F1"], cards,
                                           packets, {"RE-COVER"}), [])

    def test_lowercase_word_is_not_the_trial(self):
        names = {P._core_name("STRENGTH trial")}
        self.assertEqual(self._mismatch("Omega-3 did not improve muscle strength.", "Grip strength was measured.", names),
                         [])
        self.assertEqual(self._mismatch("In the STRENGTH trial, omega-3 did not reduce events.",
                                        "Grip strength was measured.", names), ["STRENGTH"])


class V21hRepairAndNumberTests(unittest.TestCase):
    def test_title_numbers_count_as_found(self):
        units = {"S1": dict(text="Patients received the drug."), "S2": dict(text="Outcomes improved.")}
        claim = "At 52 weeks, outcomes improved."
        self.assertEqual(P._repair_evidence(claim, ["S2"], [], units)[2], ["52"])
        ev, ctx, unfound, repaired = P._repair_evidence(claim, ["S2"], [], units,
                                                        title="Anifrolumab in active SLE: 52-week results")
        self.assertEqual((ev, ctx, unfound, repaired), (["S2"], [], [], False))

    def test_compound_splits_at_and(self):
        self.assertEqual(unsupported_numbers("Fifty-one and 58 patients responded", "51 and 58 patients responded"), [])
        self.assertEqual(numbers("Fifty-one and 58", parts=False), {"51", "58"})
        self.assertEqual(numbers("six and twelve months", parts=False), {"6", "12"})
        self.assertEqual(numbers("one hundred and fifty", parts=False), {"150"})
        self.assertEqual(numbers("nineteen hundred and eighty-four", parts=False), {"1984"})

    def test_citation_after_digit_group_keeps_integer_value(self):
        self.assertEqual(unsupported_numbers("had an estimated population of 16,287.",
                                             "an estimated population of 16 287.26, 34 This pilot program"), [])

    def test_comma_grouped_count_is_not_a_year(self):
        self.assertEqual(unsupported_numbers("Of 1,952 patients, 224 (11%) had cirrhosis.",
                                             "Of 1,925 patients, 224 (11%) had cirrhosis."), ["1952"])
        self.assertEqual(unsupported_numbers("Of 1,952 patients", "Of 1 952 patients"), [])

    def test_ten_digit_precision(self):
        self.assertEqual(unsupported_numbers("an ICER of 67 416.54 per QALY", "an ICER of 67 416.50 per QALY"),
                         ["67416.54"])
        self.assertEqual(unsupported_numbers("5,230,189 people", "a total of 5 230 189 people"), [])


if __name__ == "__main__":
    unittest.main()
