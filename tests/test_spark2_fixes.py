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

    def test_study_names_skip_descriptive_entities(self):
        plan = dict(entity_expansions=[dict(entity="AC3 knockout mice", named_study=True),
                                       dict(entity="EARLY-AF", named_study=True),
                                       dict(entity="KEYNOTE-189", named_study=False)])
        self.assertEqual(P._study_names(plan), {"EARLY-AF"})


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
        self.assertEqual(unfound, ["35.6"])  # only 2 slots were left, and the flag says so


class ClaimNumberTests(unittest.TestCase):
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
