"""Fictional endpoints. These check parser safety, not review accuracy."""
from unittest import TestCase
from research.estimand_guard26.test_review import example, loss, prepare, validate


SOURCE = ('A first overnight sensor failure occurred for 2 sensors (5%) in group blue and '
          '6 sensors (15%) in group green (hazard ratio, 0.31; 95% CI, 0.11 to 0.78).')
CARD = ('A first overnight sensor failure affected 5% versus 15% '
        '(hazard ratio 0.31; 95% confidence interval, 0.11 to 0.78).')
CLAIM = 'The hazard ratio for the overnight sensor failure endpoint was 0.31 (95% CI 0.11–0.78).'


def audit(source=SOURCE, card=CARD, claim=CLAIM, **kw):
    s, w, _ = example(source, claim, card=card)
    req = prepare(s, w)['request']
    if not req:
        return None
    record = loss(**dict(dict(before='overnight'), **kw))
    return validate(s, w, req, dict(case=req['data']['case'], C1=record))


class Endpoint(TestCase):
    def test_display_variation(self):
        for mark in ('95% CI 0.11–0.78','95% CI, 0.11 to 0.78','95% confidence interval 0.11–0.78'):
            out = audit(claim=CLAIM.replace('95% CI 0.11–0.78', mark))
            self.assertIsNotNone(out)
            self.assertIsNotNone(out['proposal'], out)
            self.assertEqual(out['proposal']['insert'], 'first ')
            self.assertEqual(out['proposal']['start'], CLAIM.index('overnight'))
            self.assertEqual(out['admission'], 'not_run')

    def test_new_unit_and_bounds_must_not_route(self):
        for claim in (CLAIM.replace('95%', '90%'), CLAIM.replace('0.11','0.10'),
                      CLAIM.replace('0.78','0.78%'), CLAIM.replace('0.31', '0.310'),
                      CLAIM.replace('hazard ratio', 'risk ratio'), CLAIM.replace('0.11','-0.11')):
            self.assertIsNone(audit(claim=claim))

    def test_no_semantic_overreach(self):
        for changes in (dict(claim=CLAIM.replace('failure', 'reboot')),
                        dict(claim=CLAIM.replace('the overnight', 'the recurrent overnight')),
                        dict(claim=CLAIM.replace('failure', 'failure or reboot')),
                        dict(source=SOURCE.replace(' and 6 sensors', ' and a reboot in 6 sensors')),
                        dict(source=SOURCE.replace('failure', 'failure or drift')),
                        dict(source=SOURCE.replace('first ', '')),
                        dict(card=CARD.replace('first ', '')),
                        dict(role='population'),dict(before='sensor'),dict(before='failure')):
            with self.subTest(changes=changes):
                result = audit(**changes)
                self.assertFalse(result and result['proposal'])

    def test_separate_arm_preposition(self):
        out = audit(source=SOURCE.replace('and 6 sensors', 'and for 6 sensors'))
        self.assertEqual(out['proposal']['insert'], 'first ')

    def test_other_statistic(self):
        start = 'The recurrent morning engine stall occurred in both groups (risk ratio, 1.22; 90% CI, 1.07–1.40).'
        card = 'In the second study, the recurrent morning engine stall had a risk ratio of 1.22 (90% CI 1.07 to 1.40).'
        claim = 'For the morning engine stall, the risk ratio was 1.22 (90% CI 1.07 to 1.40).'
        rec = audit(start, card, claim, before='morning', phrase='recurrent')
        self.assertIsNotNone(rec)
        self.assertEqual(rec['proposal']['insert'], 'recurrent ')
