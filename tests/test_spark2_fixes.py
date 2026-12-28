"""Regression tests for the v2.1f-j fixes (no model, no index): collective authors in label validation, the identity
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


class V21iSpelledOutNameTests(unittest.TestCase):
    def test_expansion_spans(self):
        self.assertTrue(P._expansion_spans("DPP", "The Diabetes Prevention Program Research Group randomized adults."))
        self.assertTrue(P._expansion_spans("USPSTF", "The U.S. Preventive Services Task Force recommends screening."))
        self.assertTrue(P._expansion_spans("IFM", "The Intergroupe Francophone du Myelome 2009 trial."))
        self.assertFalse(P._expansion_spans("DPP", "Rates of Diabetes. Prevention Program staff were trained."))
        self.assertFalse(P._expansion_spans("DPP", "a diabetes prevention program was offered"))
        self.assertFalse(P._expansion_spans("AD", "Alzheimer Disease"))  # fewer than 3 letters never match

    def test_spelled_out_needs_all_letters_and_the_number(self):
        self.assertTrue(P._spelled_out("HPTN084", "HIV Prevention Trials Network 084 demonstrated superiority."))
        self.assertTrue(P._spelled_out("DPP-OS", "follow-up in the Diabetes Prevention Program Outcomes Study showed"))
        self.assertFalse(P._spelled_out("DPP-OS", "the Diabetes Prevention Program (DPP) randomised clinical trial"))
        self.assertFalse(P._spelled_out("EMN02", "patients at 172 centres of the European Myeloma Network."))
        self.assertTrue(P._spelled_out("IFM", "The Intergroupe Francophone du Myelome 2009 trial", ["2009"]))
        self.assertFalse(P._spelled_out("IFM", "The Intergroupe Francophone du Myelome 2005 trial", ["2009"]))

    def test_spelled_out_acronym_keeps_the_label(self):
        pk = _packet(["The Diabetes Prevention Program Research Group randomized 3234 adults.",
                      "Lifestyle intervention reduced the incidence of diabetes by 58%."], ["Knowler WC"],
                     title="Reduction in the incidence of type 2 diabetes with lifestyle intervention or metformin.")
        study, bad, ident, _ = P._validate_label(dict(label="Knowler 2002 RCT (DPP)"), pk, {"question"})
        self.assertEqual(bad, [])
        self.assertEqual(study["label"], "Knowler 2002 RCT (DPP)")
        self.assertEqual(ident, "S1")  # the unit that spells the name out

    def test_spelled_out_numbered_name_gets_identity_unit(self):
        pk = _packet(["Lenalidomide, bortezomib, and dexamethasone with transplantation improved survival.",
                      "In the Intergroupe Francophone du Myelome 2009 trial, 700 patients were randomized."],
                     ["Attal M", "IFM 2009 Study"])
        study, bad, ident, _ = P._validate_label(dict(label="IFM 2009 (Attal 2017)"), pk, {"question"})
        self.assertEqual(bad, [])
        self.assertEqual(ident, "S2")

    def test_plan_named_study_finds_its_registry_line(self):
        pk = _packet(["Lecanemab reduced markers of amyloid in early Alzheimer's disease.",
                      "(Funded by Eisai and Biogen; Clarity AD ClinicalTrials.gov number, NCT03887455.)"], ["van Dyck CH"],
                     title="Lecanemab in Early Alzheimer's Disease.")
        _, bad, ident, _ = P._validate_label(dict(label="Clarity AD (van Dyck 2023)"), pk, {"question"})
        self.assertEqual((bad, ident), ([], None))  # no acronym token to key on
        _, bad, ident, _ = P._validate_label(dict(label="Clarity AD (van Dyck 2023)"), pk, {"question"},
                                             study_names={"Clarity AD"})
        self.assertEqual((bad, ident), ([], "S2"))


class V21iResolveTests(unittest.TestCase):
    EV = ("Paper: Secondary surgical cytoreduction for recurrent ovarian cancer. (Coleman 2019) - Of the patients "
          "assigned to surgery who underwent the procedure, 67% had complete gross resection. - (Funded by the National "
          "Cancer Institute; GOG-0213 ClinicalTrials.gov number, NCT00565851.)")
    LT = "GOG-0213 (Coleman 2019) Coleman 2019"
    DRAFT = "In the 2019 GOG-0213 trial, 67% of patients assigned to surgery achieved complete gross resection."

    def resolve(self, text, verdict, rev, names, ev=None, lt=None):
        return P._resolve_sentence(text, verdict, rev, set(names), ev or self.EV, lt or self.LT)

    def test_name_only_rewrite_keeps_the_original(self):
        rev = "In the 2019 Coleman trial, 67% of patients assigned to surgery achieved complete gross resection."
        self.assertEqual(self.resolve(self.DRAFT, "unsupported", rev, {"GOG-0213"}), ("keep_name", self.DRAFT))

    def test_corrected_rewrite_gets_the_name_back(self):
        rev = ("In the 2019 Coleman trial, 67% of patients assigned to surgery who underwent the procedure achieved "
               "complete gross resection.")
        self.assertEqual(self.resolve(self.DRAFT, "partially_supported", rev, {"GOG-0213"}),
                         ("revise_name", "In the 2019 GOG-0213 trial, 67% of patients assigned to surgery who underwent "
                                         "the procedure achieved complete gross resection."))

    def test_placeholder_rewrite_is_no_rewrite(self):
        self.assertEqual(self.resolve(self.DRAFT, "partially_supported", "...", {"GOG-0213"}), ("drop", None))

    def test_hyphenated_name_shortened_is_a_name_only_rewrite(self):
        ev = ("Paper: A Placebo-Controlled Trial of PCI for Stable Angina. (Rajkumar 2023) - Patients stopped all antianginal "
              "medications. - (Funded by NIHR; ORBITA-2 ClinicalTrials.gov number, NCT03742050.)")
        text = "In ORBITA-2, all antianginal medications were stopped."
        self.assertEqual(self.resolve(text, "unsupported", "In ORBITA, all antianginal medications were stopped.",
                                      {"ORBITA-2", "ORBITA"}, ev, "Rajkumar 2023 RCT (ORBITA-2) Rajkumar 2023"),
                         ("keep_name", text))

    def test_name_replaced_by_description_goes_before_the_head_noun(self):
        ev = ("Paper: Efficacy of the Herpes Zoster Subunit Vaccine in Adults 70 Years of Age or Older. (Cunningham 2016) - "
              "Solicited reactions occurred in 79.0% of vaccine recipients. - (Funded by GSK; ZOE-70 ClinicalTrials.gov "
              "number, NCT01165229.)")
        rev = "In the trial of adults 70 years of age or older, 79.0% of vaccine recipients reported solicited reactions."
        self.assertEqual(self.resolve("In ZOE-70, 79.0% of vaccine recipients reported solicited reactions.", "unsupported",
                                      rev, {"ZOE-70"}, ev, "ZOE-70 (Cunningham 2016) Cunningham 2016"),
                         ("revise_name", "In the ZOE-70 trial of adults 70 years of age or older, 79.0% of vaccine "
                                         "recipients reported solicited reactions."))

    def test_dropped_opening_is_restored_and_recased(self):
        ev = ("Paper: Oral apixaban for the treatment of acute venous thromboembolism. (Agnelli 2013) - Major bleeding "
              "occurred in 0.6% of patients who received apixaban. - (Funded by Pfizer; AMPLIFY ClinicalTrials.gov number, "
              "NCT00643201.)")
        self.assertEqual(self.resolve("In AMPLIFY, major bleeding occurred in 0.6% of patients.", "partially_supported",
                                      "Major bleeding occurred in 0.6% of patients who received apixaban.", {"AMPLIFY"},
                                      ev, "AMPLIFY (Agnelli 2013) Agnelli 2013"),
                         ("revise_name", "In AMPLIFY, major bleeding occurred in 0.6% of patients who received apixaban."))

    def test_name_deleted_with_content_is_not_restored(self):
        ev = ("Paper: DAPA-HF and DELIVER pooled. (Jhund 2022) - The effect of dapagliflozin did not vary by ejection "
              "fraction. - DAPA-HF and DELIVER enrolled 11007 patients.")
        text = ("Subgroup analyses within both trials, including by LVEF tertiles in DAPA-HF and LVEF groups in DELIVER, "
                "demonstrated no significant heterogeneity in treatment effects.")
        rev = "Subgroup analyses within both trials demonstrated no significant heterogeneity in treatment effects."
        self.assertEqual(self.resolve(text, "partially_supported", rev, {"DAPA-HF", "DELIVER"}, ev, "Jhund 2022"),
                         ("revise", rev))
        ev2 = "Paper: RIVUR. (Hoberman 2014) - Prophylaxis reduced recurrent UTI. - The PREDICT trial enrolled infants."
        text2 = "Prophylaxis reduces urinary tract infection (recurrent in RIVUR, first in PREDICT)."
        rev2 = "Prophylaxis reduces urinary tract infection (recurrent in RIVUR)."
        self.assertEqual(self.resolve(text2, "partially_supported", rev2, {"RIVUR", "PREDICT"}, ev2, "Hoberman 2014"),
                         ("revise", rev2))


class V21iWordNumberTests(unittest.TestCase):
    def test_multiplier_words_are_not_numbers(self):
        self.assertEqual(numbers("triple-negative, double-blind, single-arm, half-life 12 h", parts=False), {"12"})
        self.assertEqual(numbers("half of the patients; twice daily; once weekly", parts=False), {"0.5", "1", "2"})
        self.assertEqual(numbers("the four-year incidence; a two-fold rise; once-daily", parts=False), {"4", "2", "1"})
        self.assertEqual(numbers("half-maximal inhibition", parts=False), set())
        self.assertEqual(unsupported_numbers("In triple-negative breast cancer, 12 patients responded.",
                                             "Twelve patients with TNBC responded."), [])


class V21iVerifyPromptTests(unittest.TestCase):
    def test_verifier_counts_registry_line_names_and_judges_support_only(self):
        from spark2 import prompts
        self.assertIn("funding or registration line", prompts.VERIFY_SYSTEM)
        self.assertIn("Judge only whether the cited excerpts support this sentence", prompts.VERIFY_SYSTEM)


class V21iStripLabelTests(unittest.TestCase):
    def strip(self, text, papers, printed="Title of the paper. Results were reported."):
        return P._strip_labels(text, papers, printed)

    def test_author_and_year_labels_go(self):
        self.assertEqual(self.strip("In the 2013 Sihvonen sham-controlled trial, eligibility required no osteoarthritis.",
                                    [(["Sihvonen R", "Paavola M"], 2013)]),
                         "In the sham-controlled trial, eligibility required no osteoarthritis.")
        self.assertEqual(self.strip("In the Colombel 2010 trial of adults with Crohn's disease, 56.8% achieved remission.",
                                    [(["Colombel JF"], 2010)]),
                         "In the trial of adults with Crohn's disease, 56.8% achieved remission.")
        self.assertEqual(self.strip("In the 2007 Hato et al. trial, recovery was 96.5% (p < 0.05).", [(["Hato N"], 2007)]),
                         "In the trial, recovery was 96.5% (p < 0.05).")
        self.assertEqual(self.strip("In the 2019 GOG-0213 trial, 67% achieved complete gross resection.", [(["Coleman RL"], 2019)]),
                         "In the GOG-0213 trial, 67% achieved complete gross resection.")
        self.assertEqual(self.strip("A 2018 analysis of the cohort found higher risk.", [(["Smith J"], 2018)]),
                         "An analysis of the cohort found higher risk.")

    def test_citation_groups_and_by_phrases_go(self):
        self.assertEqual(self.strip("Stroke risk rose with hormone therapy (Gu 2024, Magliano 2006, WHI 2007).",
                                    [(["Gu Y"], 2024), (["Rossouw JE"], 2007)]),
                         "Stroke risk rose with hormone therapy.")
        self.assertEqual(self.strip("In the 2011 randomized controlled trial (Louie et al.), fidaxomicin was noninferior.",
                                    [(["Louie TJ"], 2011)]),
                         "In the randomized controlled trial, fidaxomicin was noninferior.")
        self.assertEqual(self.strip("In the 2024 study by Imperiale et al., the test had a sensitivity of 43.4%.",
                                    [(["Imperiale TF"], 2024)]),
                         "In the study, the test had a sensitivity of 43.4%.")
        self.assertEqual(self.strip("In the experiments reported by Jiang et al., hTERT expression kept growth control.",
                                    [(["Jiang XR"], 1999)]),
                         "In the experiments, hTERT expression kept growth control.")
        self.assertEqual(self.strip("In the 2013 Katz (METEOR) physical therapy trial, eligibility required osteoarthritis.",
                                    [(["Katz JN"], 2013)]),
                         "In the METEOR physical therapy trial, eligibility required osteoarthritis.")

    def test_what_stays(self):
        keep = [("The 2012 Kanfi et al. study found an effect in males, whereas the 2021 Roichman et al. study found it in both.",
                 [(["Kanfi Y"], 2012), (["Roichman A"], 2021)]),  # the labels tell the studies apart
                ("Hato reported a significant benefit, whereas Kawaguchi found none.", [(["Hato N"], 2007), (["Kawaguchi K"], 2007)]),
                ("Among the Black participants in the trial, the hazard ratio was 0.80 (HR, 0.80; 95% CI, 0.70 to 0.91).",
                 [(["Black DM"], 2007)]),
                ("In the 2014 RIVUR trial, scarring did not differ.", [(["RIVUR Trial Investigators"], 2014)]),
                ("Both the 2011 and 2012 trials met noninferiority (P = .003).", [(["Louie TJ"], 2011)])]
        for text, papers in keep[:4]:
            self.assertEqual(self.strip(text, papers), text.replace("In the 2014 RIVUR", "In the RIVUR") if "RIVUR" in text else text)
        self.assertEqual(self.strip(*keep[4]), keep[4][0])
        # a label the excerpt prints stays
        self.assertEqual(self.strip("In the 2014 RIVUR trial, scarring did not differ.", [(["Hoberman A"], 2014)],
                                    printed="RIVUR enrolled children between 2007 and 2011; published 2014"),
                         "In the 2014 RIVUR trial, scarring did not differ.")


class V21jTests(unittest.TestCase):
    def test_revision_ok_accepts_inflections_and_function_words_not_new_names(self):
        ev = ("Paper: Ibrutinib resistance in chronic lymphocytic leukemia (Lampson 2021; PMID 1) - Patients receiving "
              "ibrutinib treatment developed BTK mutations. Antibiotic prophylaxis reduced infection.")
        self.assertTrue(P._revision_ok("BTK mutations were found.",
                                       "BTK mutations were found in approximately one case of leukemia treated with ibrutinib.", ev))
        self.assertFalse(P._revision_ok("X with prophylaxis.", "X with prophaxis.", ev))  # a misspelling
        self.assertFalse(P._revision_ok("In the trial, X.", "In the KEYNOTE-407 trial, X.", "KEYNOTE-189 trial results"))
        self.assertFalse(P._revision_ok("In the trial, X.", "In the randomized trial, X.", ev))  # design not in the text

    def test_year_before_a_trial_name_goes_even_when_comparing(self):
        self.assertEqual(P._strip_labels("The 2019 GOG-0213 and 2021 DESKTOP III trials disagree on survival.",
                                         [(["Coleman RL"], 2019), (["Harter P"], 2021)], ""),
                         "The GOG-0213 and DESKTOP III trials disagree on survival.")
        self.assertEqual(P._strip_labels("Resection was 75.5% in the 2021 DESKTOP III trial and 67% in the 2019 GOG-0213 trial.",
                                         [(["Harter P"], 2021), (["Coleman RL"], 2019)], ""),
                         "Resection was 75.5% in the DESKTOP III trial and 67% in the GOG-0213 trial.")

    def test_title_only_specific_word_cites_the_unit_that_states_it(self):
        pk = _packet(["Efficacy against severe gastroenteritis was 78.9%.",
                      "In Chinese infants, RV5 was efficacious against severe RVGE.", "Adverse events were similar."],
                     ["Mo Z"], title="Efficacy of a pentavalent rotavirus vaccine in Chinese infants.")
        card = dict(id="P1.F1", paper_key=pk["key"], evidence=["S1"], context=[])
        out = P._title_term_units("In the Chinese trial, efficacy against severe gastroenteritis was 78.9%.", ["P1.F1"],
                                  {"P1.F1": card}, {pk["key"]: pk})
        self.assertEqual(out, {pk["key"]: ["S2"]})
        self.assertEqual(P._title_term_units("Efficacy against severe gastroenteritis was 78.9%.", ["P1.F1"],
                                             {"P1.F1": card}, {pk["key"]: pk}), {})


class V21lTitleTermTests(unittest.TestCase):
    """Title-only words are checked paper by paper; the paper's own study name never blocks the repair."""

    def _two_papers(self, a_units, b_units):
        a = dict(_packet(a_units, ["Roe A"], title="Drug X vs Drug Y in Patients With Type 1 Diabetes: The ALPHA-1 Randomized Trial."), key="A")
        b = dict(_packet(b_units, ["Doe B"], title="Drug X vs Drug Y in Patients With Type 2 Diabetes: The ALPHA-2 Randomized Trial."), key="B")
        cards = {"PA.F1": dict(id="PA.F1", paper_key="A", evidence=["S2"], context=[], study=dict(label="ALPHA-1")),
                 "PB.F1": dict(id="PB.F1", paper_key="B", evidence=["S2"], context=[], study=dict(label="ALPHA-2"))}
        return cards, {"A": a, "B": b}

    def test_word_printed_by_one_paper_does_not_cover_the_other(self):
        cards, pks = self._two_papers(
            ["Among adults with type 1 diabetes, drug X lowered hypoglycemia.", "Severe hypoglycemia was 10% vs 17%."],
            ["The trial enrolled adults with type 2 diabetes.", "Adults with type 2 diabetes had 1.6% vs 2.4% severe events."])
        out = P._title_term_units("ALPHA-1 (Type 1 diabetes) and ALPHA-2 (Type 2 diabetes) both showed fewer events with drug X.",
                                  ["PA.F1", "PB.F1"], cards, pks)
        self.assertEqual(out, {"A": ["S1"]})

    def test_word_number_term_needs_its_number(self):
        cards, pks = self._two_papers(
            ["A subgroup also had type 2 diabetes.", "Severe hypoglycemia was 10% vs 17%.", "All had type 1 diabetes for over 2 years."],
            ["Adults with type 2 diabetes were enrolled.", "Adults with type 2 diabetes had 1.6% vs 2.4% severe events."])
        out = P._title_term_units("In ALPHA-1, in type 1 diabetes, severe hypoglycemia was 10% vs 17%.", ["PA.F1"], cards, pks)
        self.assertEqual(out, {"A": ["S3"]})

    def test_nothing_added_when_the_cited_units_print_it(self):
        cards, pks = self._two_papers(
            ["Background.", "Among adults with type 1 diabetes, severe hypoglycemia was 10% vs 17%."], ["x", "y"])
        self.assertEqual(P._title_term_units("In ALPHA-1 (Type 1 diabetes), severe hypoglycemia was 10% vs 17%.",
                                             ["PA.F1"], cards, pks), {})


class OpenCoverageVariantTests(unittest.TestCase):
    def test_variant_differs_only_in_the_open_ended_rule(self):
        from spark2 import prompts as PR
        self.assertNotEqual(PR.MAP_SYSTEM, PR.MAP_SYSTEM_COVERAGE)
        self.assertIn("plan the 4-8 most central key points", PR.MAP_SYSTEM_COVERAGE)
        self.assertIn("plan only the 3-6 most central key points", PR.MAP_SYSTEM)
        self.assertIn("write 4-8 sentences", PR.WRITE_SYSTEM_COVERAGE)
        self.assertEqual(PR.WRITE_SYSTEM.replace("write 3-6 sentences (about 80-160 words)", "write 4-8 sentences (about 100-200 words)"),
                         PR.WRITE_SYSTEM_COVERAGE)


class BroadModeTests(unittest.TestCase):
    def test_gate_is_the_single_question_form(self):
        self.assertTrue(P.is_broad_question("How does menopausal hormone therapy (HT) affect cardiovascular risk in postmenopausal women?"))
        self.assertTrue(P.is_broad_question("What are the new findings in VEGF tumor angiogenesis since 2019?"))
        self.assertFalse(P.is_broad_question("How do two trials compare? Give the hazard ratio for each. Report adverse events."))
        self.assertFalse(P.is_broad_question("What did trial A report? For each arm, give the percentage."))

    def test_broad_variants_change_only_the_open_ended_rules(self):
        from spark2 import prompts as PR
        self.assertIn("build the plan around 2-3 anchor papers in depth", PR.MAP_SYSTEM_BROAD)
        self.assertEqual(len(PR.MAP_SYSTEM_BROAD.split("\n")), len(PR.MAP_SYSTEM.split("\n")))
        self.assertIn("4-7 information-dense sentences", PR.WRITE_SYSTEM_BROAD)
        self.assertIn("related findings of the same paper may share a sentence", PR.WRITE_SYSTEM_BROAD)


class AnchorDepthPlanTests(unittest.TestCase):
    def test_adds_uncited_question_linked_cards_of_anchors_only(self):
        cards = [dict(id="P1.F1", claim="a1", facets=["f1"]), dict(id="P1.F2", claim="a2", facets=["f1"]),
                 dict(id="P1.F3", claim="a3", facets=[]), dict(id="P2.F1", claim="b1", facets=["f2"]),
                 dict(id="P3.F1", claim="c1", facets=["f1"])]
        emap = dict(anchor_papers=[dict(paper="P1"), dict(paper="P2")], key_points=[dict(point="x", kind="finding", cards=["P1.F1", "P3.F1"])])
        out, added = P._anchor_depth_plan(emap, cards, k=3, per=3)
        self.assertEqual(added, ["P1.F2", "P2.F1"])
        self.assertEqual([kp["cards"] for kp in out["key_points"]], [["P1.F1", "P3.F1"], ["P1.F2"], ["P2.F1"]])


class FocalDeepTests(unittest.TestCase):
    def test_focal_papers_are_round1_anchors_fulltext_first(self):
        packets = [dict(key="k1", rank=1, fulltext=False), dict(key="k2", rank=2, fulltext=True),
                   dict(key="k3", rank=3, fulltext=True), dict(key="k4", rank=4, fulltext=False)]
        emap = dict(anchor_papers=[dict(paper="P1"), dict(paper="P3"), dict(paper="P1"), dict(paper="P9"), dict(paper="P2")])
        self.assertEqual([pk["key"] for pk in P._focal_packets(emap, packets, k=2)], ["k3", "k2"])
        self.assertEqual([pk["key"] for pk in P._focal_packets(emap, packets, k=5)], ["k3", "k2", "k1"])
        self.assertEqual(P._focal_packets(dict(anchor_papers=[]), packets), [])

    def test_deep_packet_keeps_original_ids_and_appends_new_units(self):
        class FakeRet:
            def get_pubmed(self, pmid):
                return dict(pmid=pmid, pmcid="PMC1", abstract="", title="t")

            def get_pubmed_by_pmcid(self, pmcid):
                return None

            def packet(self, doc, q, n_passages=6, max_units=60):
                texts = ["Abstract sentence one.", "Results sentence A.", "Results sentence B.", "Results sentence C."]
                return dict(units=[dict(text=t, section="Body", src="pmc", id=f"S{i}") for i, t in enumerate(texts, 1)])

        pipe = P.Pipeline(None, FakeRet(), None, cfg=dict(deep_units=3))
        pk = dict(key="1", pmid="1", pmcid="PMC1", fulltext=True, title="t", year=2020,
                  units=[dict(id="S1", text="Abstract sentence one.", section="Abstract", src="abstract"),
                         dict(id="S2", text="Results sentence B.", section="Body", src="pmc")])
        dpk = pipe._deep_packet(pk, "q")
        self.assertEqual([(u["id"], u["text"]) for u in dpk["units"]],
                         [("S1", "Abstract sentence one."), ("S2", "Results sentence B."), ("S3", "Results sentence A.")])
        self.assertEqual(dpk["deep_added"], 1)
        self.assertIsNone(pipe._deep_packet(dict(pk, fulltext=False), "q"))

    def test_dedup_against_drops_repeats_of_the_same_paper(self):
        old = [dict(claim="Glis2 inactivation suppressed cyst formation in Pkd1 mouse models.", evidence=["S6"])]
        new = [dict(claim="In Pkd1 mouse models, Glis2 inactivation suppressed cyst formation.", evidence=["S40"]),
               dict(claim="Glis2 antisense oligonucleotides reduced cyst cell proliferation.", evidence=["S6"]),
               dict(claim="Glis2 antisense oligonucleotides reduced inflammatory and pro-fibrotic changes.", evidence=["S52", "S53"])]
        self.assertEqual([c["evidence"] for c in P._dedup_against(new, old)], [["S52", "S53"]])

    def test_focal_depth_plan_alternates_first_and_deep_results(self):
        cards = [dict(id="P2.F1", paper_key="b", claim="b1", facets=["f1"]), dict(id="P2.F2", paper_key="b", claim="b2", facets=["f1"]),
                 dict(id="P2.F3", paper_key="b", claim="b3", facets=["f1"], direction="background"),
                 dict(id="P2.D1", paper_key="b", claim="bd1", facets=["f2"]), dict(id="P2.D2", paper_key="b", claim="bd2", facets=["f2"]),
                 dict(id="P5.F1", paper_key="e", claim="e1", facets=["f1"]), dict(id="P5.D1", paper_key="e", claim="ed1", facets=[]),
                 dict(id="P7.F1", paper_key="g", claim="g1", facets=["f1"])]
        emap = dict(key_points=[dict(point="x", kind="finding", cards=["P2.F1"])])
        out, added = P._focal_depth_plan(emap, cards, ["b", "e"], per=3, cap=10)
        self.assertEqual(added, ["P2.F2", "P2.D1", "P2.D2", "P5.F1"])
        out, added = P._focal_depth_plan(emap, cards, ["b", "e"], per=3, cap=3)
        self.assertEqual(added, ["P2.F2", "P2.D1"])

    def test_method_variants_extend_the_base_prompts(self):
        from spark2 import prompts as PR
        self.assertIn("how the result was established", PR.READ_SYSTEM_METHOD)
        self.assertIn("already extracted", PR.READ_SYSTEM_DEEP)
        self.assertIn("how the result was established", PR.READ_SYSTEM_DEEP)
        self.assertIn("how the result was established when the card states it", PR.WRITE_SYSTEM_BROAD_METHOD)
        self.assertNotIn("how the result was established", PR.READ_SYSTEM)
        self.assertNotIn("how the result was established", PR.WRITE_SYSTEM_BROAD)


class V21jQuestionNameTests(unittest.TestCase):
    Q = "compare the zuma 7 and belinda trials of second line car t cell therapy"

    def test_question_trial_on_the_other_trials_report_is_swapped(self):
        pk = _packet(["The median event-free survival in both groups was 3.0 months.",
                      "(Funded by Novartis; BELINDA ClinicalTrials.gov number, NCT03570892.)"], ["Bishop MR"],
                     title="Second-Line Tisagenlecleucel or Standard Care in Aggressive B-Cell Lymphoma.")
        study, bad, ident, _ = P._validate_label(dict(label="Bishop 2022 RCT (ZUMA-7)"), pk, {self.Q}, {"ZUMA-7", "BELINDA"})
        self.assertEqual(bad, ["ZUMA-7"])
        self.assertEqual(study["label"], "Bishop 2022 RCT (BELINDA)")
        self.assertEqual(study["name_swap"], "BELINDA")
        self.assertEqual(ident, "S2")

    def test_question_trial_kept_when_the_paper_prints_no_other_question_trial(self):
        pk = _packet(["Axicabtagene ciloleucel improved event-free survival."], ["Locke FL"],
                     title="Axicabtagene Ciloleucel as Second-Line Therapy for Large B-Cell Lymphoma.")
        study, bad, _, _ = P._validate_label(dict(label="Locke 2022 RCT (ZUMA-7)"), pk, {self.Q}, {"ZUMA-7", "BELINDA"})
        self.assertEqual(bad, [])
        self.assertEqual(study["label"], "Locke 2022 RCT (ZUMA-7)")

    def test_a_trial_only_mentioned_in_the_body_is_not_swapped_in(self):
        pk = _packet(["Results were consistent with those of BELINDA in routine care."], ["Garly R"],
                     title="CAR T-cell therapy in routine care in Denmark.")
        study, bad, _, _ = P._validate_label(dict(label="Garly 2023 cohort (ZUMA-7)"), pk, {self.Q}, {"ZUMA-7", "BELINDA"})
        self.assertEqual(bad, ["ZUMA-7"])
        self.assertNotIn("name_swap", study)


if __name__ == "__main__":
    unittest.main()
