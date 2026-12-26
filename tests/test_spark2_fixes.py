"""Regression tests for the v2.1f fixes (no model, no index): collective authors in label validation, the identity
guard's name filter, evidence repair that keeps the reader's own ids, and claim-side number matching."""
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
                  "2018 stage III pembrolizumab report", "2021 PTBP1 knockdown study", "BRCA1 carriers"]:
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


if __name__ == "__main__":
    unittest.main()
