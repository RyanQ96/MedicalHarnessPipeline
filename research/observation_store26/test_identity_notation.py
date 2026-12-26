"""Additional neutral checks: design cues are not scope; intervals are not identities."""
import unittest

from .test_result_identity import run_case


NAME = 'Maple Paper Project'
CLAIM = f'In the {NAME}, the mean was 12 folds.'
DEF = f'The {NAME} (MPP) randomised controlled trial compared papers.'
ROW = 'In MPP, the mean was 12 folds (90% CI 8–16).'


class NotationTest(unittest.TestCase):
    def test_four_immutable_offsets(self):
        definition = '🍂 ' + DEF
        result = '★ ' + ROW
        edge, = run_case(definition, result, CLAIM)
        d = edge['definition']
        self.assertEqual(d['role'], 'additional')
        for piece, line, token in [(edge['claim_name'], CLAIM, NAME),
                                   (edge['result_alias'], result, 'MPP'),
                                   (d['alias'], definition, 'MPP'),
                                   (d['name'], definition, NAME)]:
            self.assertEqual(piece['text'], token)
            self.assertEqual(line[piece['start']:piece['end']], token)

    def test_design_modifiers(self):
        for cue in ('randomized trial', 'randomised clinical trial',
                    'multicenter randomized controlled trial', 'prospective cohort',
                    'placebo-controlled double-blind study', 'open label trial'):
            self.assertTrue(run_case(f'The {NAME} (MPP) {cue} began.', ROW, CLAIM), cue)

    def test_scope_modifiers_still_refused(self):
        for words in ('extension study', 'pilot trial', 'substudy', 'subgroup',
                      'phase 6 trial', 'ancillary cohort', 'follow-up study',
                      'rating controlled trial', 'version 10 randomized trial'):
            self.assertFalse(run_case(f'The {NAME} (MPP) {words} began.', ROW, CLAIM), words)

    def test_complete_interval(self):
        for expr in ('90% CI −8.2 to 16.9', '90% CI: 8-16', '90% CI, 8–16',
                     '99.5% CI 8% to 16%', '90% CI 8 - 16; 80% CI 7–17'):
            self.assertTrue(run_case(DEF, ROW.replace('90% CI 8–16', expr), CLAIM), expr)

    def test_no_blanket_uppercase_exception(self):
        for expr in ('CI', 'CI 8-16', '90% CI', '90% CI 8 to MPP', '90% CI 8',
                     '90% CI 8–16X', '90% CI 8–16 and CI', '90% ZZ 8–16',
                     '90% CI 8–16 vs XYZ', '90% CI 8–16; pooled analysis'):
            self.assertFalse(run_case(DEF, ROW.replace('90% CI 8–16', expr), CLAIM), expr)

    def test_rival_definitions(self):
        for extra in ('Control Ink Study (CI) counted stars.',
                      'Maple Pin Project (MPP) trial counted stars.', DEF):
            self.assertFalse(run_case(DEF, ROW, CLAIM, extra))

    def test_longer_scope_and_alias(self):
        for wrong in ('MPP-E', 'MPP1', 'MPP extension', 'follow-up of MPP'):
            self.assertFalse(run_case(DEF, ROW.replace('MPP', wrong), CLAIM))
        for wrong in ('Maple Paper Project Extension', 'Maple Paper Project II'):
            self.assertFalse(run_case(DEF, ROW, CLAIM.replace(NAME, wrong)))

    def test_measurement_label_not_a_trial(self):
        for bad in ('Maple Paper Index', 'Maple Paper Questionnaire', 'Maple Paper Score'):
            self.assertFalse(run_case(DEF.replace(NAME, bad), ROW, CLAIM.replace(NAME, bad)))
