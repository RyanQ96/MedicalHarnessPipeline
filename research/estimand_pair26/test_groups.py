"""Fictional comparison and veto contract tests. These do not measure accuracy."""
from copy import deepcopy
from unittest import TestCase
from research.estimand_proof26.test_proof import example
from research.estimand_pair26 import prepare, validate


SOURCE = ('A first overnight sensor failure event occurred in 2 devices (5%) in the amber group '
          'and in 6 devices (15%) in the slate group (hazard ratio, 0.31; 95% CI, 0.11 to 0.78).')
CARD = ('A first overnight sensor failure event occurred in 5% of the amber group versus '
        '15% of the slate group (hazard ratio, 0.31; 95% CI 0.11 to 0.78).')
DRAFT = 'The hazard ratio for the overnight sensor failure endpoint was 0.31 (95% CI 0.11–0.78).'
FINAL = DRAFT[:-1] + ' for amber versus slate.'


def fixture(source=SOURCE, card=CARD, draft=DRAFT, final=FINAL):
    s, w = example(source=source, card=card, claim=final)
    w['first_draft'] = [dict(w['candidate'][0], text=draft)]
    return s, w


class GroupPair(TestCase):
    def test_counts_and_ordered_rates(self):
        for modifier in ('first', 'recurrent', 'total'):
            with self.subTest(modifier=modifier):
                s,w = fixture(SOURCE.replace('first', modifier), CARD.replace('first', modifier))
                req = prepare(s,w)['request']
                self.assertIsNotNone(req)
                d = req['data']
                self.assertEqual({x[0]['text'] for x in d['options'].values()},
                                 {FINAL, FINAL.replace('overnight', modifier+' overnight')})
                self.assertEqual(w['candidate'][0]['text'], FINAL)

    def test_safety_vetoes(self):
        for change in (dict(final=FINAL.replace('amber versus slate','slate versus amber')),
                       dict(final=FINAL.replace('slate','ash')),
                       dict(card=CARD.replace('15%', '16%')),dict(card=CARD.replace('slate','ash')),
                       dict(source=SOURCE.replace('amber','green')),
                       dict(source=SOURCE.replace('failure event','failure or reset event')),
                       dict(draft=DRAFT.replace('overnight', 'recurrent overnight')),
                       dict(source=SOURCE.replace('first','first-line')),
                       dict(source=SOURCE.replace('A first','Not a first')),
                       dict(final=FINAL.replace('0.11','0.12')),
                       dict(final=FINAL.replace('endpoint','and reset endpoint')),
                       dict(final=FINAL.replace('endpoint','recurrent endpoint'))):
            with self.subTest(change=change):
                self.assertIsNone(prepare(*fixture(**change))['request'])

    def test_closed_enums_on_synthetic_input(self):
        s,w=fixture();req=prepare(s,w)['request'];d=req['data'];cur=d['current'];alt='A' if cur=='B' else 'B'
        z={k:f['enum'][0] for k,f in req['schema']['properties'].items()}
        z.update(draft_meaning='under_specified', better=alt, decision=alt)
        z[cur+'_meaning']='under_specified';z[alt+'_meaning']='explicit'
        good=validate(s,w,req,z);self.assertEqual(good['status'],'proposed');self.assertEqual(good['admission'],'not_run')
        self.assertEqual(good['proposal']['start'],FINAL.index('overnight'))
        for k in ('study','arms','population','analysis','time','endpoint','only_counting_changed',
                  'uncertainty','grammatical','unambiguous','fully_supported','estimate_and_direction',
                  'same_observation','material_omission','draft_meaning',cur+'_meaning',alt+'_meaning'):
            self.assertIsNone(validate(s,w,req,{**z,k:'uncertain'})['proposal'])
        stale=deepcopy(w);stale['candidate'][0]['text']=FINAL.replace('slate','ash')
        self.assertIsNone(validate(s,stale,req,z)['proposal'])
