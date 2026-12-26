from copy import deepcopy
from unittest import TestCase
from research.estimand_proof26.test_proof import example, prepare, REG
from research.estimand_proof26 import fields


def case(anonymous=False):
    effect = 'A first emergency sensor failure occurred (hazard ratio, 0.72; 95% CI 0.54 to 0.96).'
    card = 'A first emergency sensor failure had a hazard ratio of 0.72 (95% CI 0.54 to 0.96).'
    if anonymous:
        card = 'In the per-protocol analysis, a' + card[1:]
    claim = 'The hazard ratio for the emergency sensor failure endpoint was 0.72 (95% CI 0.54 to 0.96).'
    s,w = example('U' if anonymous else 'P', name='' if anonymous else 'GROVE', registration=REG if anonymous else '', method='The analysis set was the per-protocol population.' if anonymous else 'A single sensor source was used.', source=effect, card=card, claim=claim)
    w['first_draft'] = deepcopy(w['candidate'])
    item, = prepare(s,w)['positions']
    return item, w, s


def record(value='not_stated',location='',quote=''):
    return dict(value=value,location=location,quote=quote)


def outputs():
    src = dict(counting=record('first_event','main#a1','first'),analysis=record())
    card = dict(counting=record('first_event','card','first'),analysis=record())
    empty = dict(counting=record(),analysis=record())
    return [dict(report=src),dict(card=card),dict(draft=empty,completion=deepcopy(empty))]


class Fields(TestCase):
    def test_separate_and_reversible(self):
        x,w,s=case();before=deepcopy(w);a,b,c=fields.requests(x,w)
        self.assertEqual([list(z[1]['targets']) for z in [a,b,c]],[['report'],['card'],['draft','completion']])
        self.assertNotIn('first emergency',str(c[1]))
        self.assertNotIn('main#a1',str(b[1]))
        audit=fields.validate(x,w,outputs())
        self.assertEqual(audit['verdicts'],dict(counting='loss_in_draft',analysis='absent'))
        patch=fields.propose(x,w,audit,s);self.assertEqual(patch['insert'],'first ')
        self.assertEqual(patch['start'],w['candidate'][0]['text'].index('emergency'))
        self.assertEqual(before,w)

    def test_cited_context_and_report_only(self):
        x,w,s=case(True);out=outputs()
        out[0]['report']['analysis']=record('per_protocol','main#a0','per-protocol')
        out[1]['card']['analysis']=record('per_protocol','card','per-protocol')
        audit=fields.validate(x,w,out);self.assertEqual(audit['verdicts']['analysis'],'loss_in_draft')
        self.assertIsNone(fields.propose(x,w,audit,s))
        out[0]['report']['analysis']['location']='main#a1'
        self.assertEqual(fields.validate(x,w,out)['verdicts']['analysis'],'unresolved')

    def test_abstention_and_failed_copy(self):
        x,w,s=case()
        for side,field,value in [('report','counting',record('first_event','main#a0','per-protocol')),
                                 ('card','counting',record('first_event','card','emergency')),('card','counting',record('ambiguous')),
                                 ('draft','analysis',record('ambiguous')),('draft','counting',record('recurrent_events','draft','recurrent')),
                                 ('completion','counting',record('not_stated','completion','failure'))]:
            out=outputs();next(o[side] for o in out if side in o)[field]=value
            self.assertIsNone(fields.propose(x,w,fields.validate(x,w,out),s))

    def test_contract(self):
        x,w,s=case();out=outputs()
        for altered in (out[:2],out[::-1],out+[{}]):
            with self.assertRaises(ValueError):fields.validate(x,w,altered)
        out[1]['card']['counting']['location']='main#a1'
        with self.assertRaises(ValueError):fields.validate(x,w,out)
