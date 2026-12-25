"""Loaded by the isolated CPU runner only with the preceding Writer pinned."""
from __main__ import BASE, deliver
from copy import deepcopy
from hashlib import sha256
import json
import unittest

from medharness import full_writer, semantic_position as semantic
from medharness.pipeline import Harness, State


SCOPE = 'This post hoc report of the LARCH trial included the entire randomized warehouse cohort.'
RESULT = 'Overall, sorting errors affected 7% of workers using scanners and 11% using paper.'
ANCHOR = 'We conducted the randomized LARCH trial at warehouses (NCT00000091).'
METHOD = 'All enrolled workers handled parcels weighing above 50 kg.'
UNRELATED = 'Scanner faults occurred in 19% of shifts.'
CLAIM = 'For workers handling parcels above 50 kg, LARCH reported sorting errors in 7% with scanners versus 11% with paper.'


def warehouse(scope=SCOPE, result=RESULT, anchor=ANCHOR, method=METHOD, extra=None):
    s = State('fiction', 'The question is never evidence. (private marker)')
    reports = [
        ('Post hoc analysis of sorting', [scope, result]),
        ('Original scanner experiment', [anchor, method, UNRELATED]),
        ('Other experiment', [anchor.replace('LARCH', 'ELDER').replace('91', '92'), METHOD, UNRELATED]),
        ('Pooled analysis', ['A pooled analysis of the LARCH trial and ELDER trial.', METHOD, UNRELATED]),
        ('Packaging', ['Shifts were rotated monthly.']),
    ]
    if extra:
        reports.append(extra)
    for i, (title, excerpts) in enumerate(reports, 1):
        key = str(i)
        doc = s.docs[key] = dict(key=key, pmid=key, title=title, year=2025, abstract='\n'.join(excerpts))
        spans = Harness.spans_of(None, doc)[1:]
        ids = [sp['id'] for sp in spans]
        s.spans.update({sp['id']: sp for sp in spans})
        s.evidence.extend(ids)
        s.answer.append(dict(text='card prose marker ' + key, spans=ids[::-1]))
    return s


def draft(text=CLAIM):
    return [dict(uses=['U5'], text='Shifts were rotated monthly.'),
            dict(uses=['U1', 'U1'], text=text)]


def approve(data):
    def quote(text):
        source, = [sid for sid, sp in data['original']['excerpts'].items() if text in sp['text']]
        return dict(source=source, quote=text)
    return dict(decision='propose', checks=dict.fromkeys(semantic._CHECKS, True),
                result=quote(RESULT), overall=quote('the entire randomized warehouse cohort'),
                definition=METHOD, qualifier='parcels above 50 kg')


def run(s, rows=None, review=approve, **kw):
    return deliver(s, rows or draft(), enabled=None, settings=dict(semantic_position=True),
                   review=review, **kw)


class SemanticPosition(unittest.TestCase):
    def test_preflight_reproduces_actual_offer_and_export(self):
        s = warehouse()
        rows = draft()
        before = deepcopy(s)
        audit, raw = semantic.reconstruct(s, dict(sentences=rows))
        self.assertEqual(audit['status'], 'offered', audit)
        self.assertEqual(s, before)
        base = deliver(s, rows, BASE, None)
        v1 = deliver(s, rows, BASE, True, edit=CLAIM.replace('reported', 'documented'))
        self.assertEqual(v1.log['guarded_position']['reason'], 'draft_drift')
        self.assertEqual(base.log['flags'], [[], ['unlocated_number']])
        self.assertEqual(base.log['final_indices'], [1])
        r = run(s)
        self.assertEqual(list(r.raw), ['write', 'complete', 'condition_review', 'local', 'whole'])
        self.assertEqual(r.raw['condition_review'], raw)
        self.assertEqual(audit['request_sha256'], sha256(raw).hexdigest())
        self.assertEqual(json.loads(raw)['max_tokens'], 3072)
        for tag in ('write', 'complete'):
            self.assertEqual(r.raw[tag], base.raw[tag])
        for forbidden in ('private marker', 'card prose marker', UNRELATED, 'ELDER', 'pooled analysis of'):
            self.assertNotIn(forbidden, raw.decode())
        for witness in (SCOPE, RESULT, ANCHOR, METHOD, CLAIM):
            self.assertIn(witness, raw.decode())
        self.assertEqual(r.log['semantic_position']['status'], 'proposed', r.log)
        self.assertEqual(r.log['collapsed_uses_positions'], [2])
        self.assertEqual(r.log['final_indices'], [1, 2])
        self.assertEqual(r.log['attempts'], 5)
        self.assertEqual(r.answer[1], dict(text=CLAIM, spans=['1#a1', '1#a0', '2#a1', '2#a0']))
        for cases in (r.data['local']['cases'], r.data['whole']['answer']):
            case, = [c for c in cases if c['index'] == 2]
            self.assertEqual(case['text'], CLAIM)
            self.assertCountEqual([e['text'] for e in case['excerpts'].values()], [SCOPE, RESULT, METHOD, ANCHOR])
        self.assertEqual(r.row['sentences'][1]['sentence2']['supported_citations'], ['2', '3'])
        self.assertEqual(r.row['references'][2]['ref_excerpt'], METHOD + ' ... ' + ANCHOR)
        self.assertNotIn(UNRELATED, r.wire.decode())

    def test_completed_text_replay_and_question_invariance(self):
        s = warehouse()
        first = dict(sentences=draft())
        edit = CLAIM.replace('reported', 'documented')
        completed = dict(sentence1=first['sentences'][0]['text'], sentence2=edit)
        r = run(s, edit=edit)
        self.assertEqual(r.answer[-1]['text'], edit)
        s.question = 'A contradictory question about parcels below 50 kg.'
        _, raw = semantic.reconstruct(s, first, completed)
        self.assertEqual(raw, r.raw['condition_review'])
        self.assertNotEqual(raw, semantic.reconstruct(s, first)[1])
        self.assertEqual(run(s, edit=edit).raw['condition_review'], raw)
        self.assertEqual(run(s, draft(CLAIM.replace('7%', '9%')), edit=CLAIM).log['semantic_position']['status'],
                         'no_join')

    def no_offer(self, s, rows=None, status='no_join'):
        rows = rows or draft()
        audit, raw = semantic.reconstruct(s, dict(sentences=rows))
        self.assertEqual(audit['status'], status, audit)
        self.assertIsNone(raw)
        r = run(s, rows, review=None)
        base = deliver(s, rows, BASE, None)
        self.assertEqual(r.raw, base.raw)
        self.assertEqual(r.wire, base.wire)
        self.assertEqual(r.log['semantic_position'], audit)
        self.assertNotIn('condition_review', r.raw)

    def test_identity_and_conditions(self):
        for change in (dict(anchor=ANCHOR.replace('LARCH', 'LARCH-2')),
                       dict(scope=SCOPE.replace('LARCH', 'ELM')),
                       dict(scope=SCOPE.replace('LARCH', 'LARCH-2')),
                       dict(scope=SCOPE.replace('LARCH trial', 'LARCH and ELDER trials')),
                       dict(scope=SCOPE + ' Trial registration NCT00000099.'),
                       dict(scope=SCOPE.replace('post hoc', 'pooled')),
                       dict(method=METHOD.replace('above', 'below')),
                       dict(method=METHOD.replace('above', 'at least')),
                       dict(method=METHOD.replace('kg', 'mg')),
                       dict(method=METHOD.replace('All enrolled workers', 'A subgroup of workers')),
                       dict(method=METHOD[:-1] + ', and sorting errors occurred in 19% of shifts.'),
                       dict(method='Workers reduced errors by above 50 kg.'),
                       dict(anchor='LARCH trial workers experienced scanner faults in 19% of shifts.')):
            with self.subTest(change=change):
                self.no_offer(warehouse(**change))
        self.no_offer(warehouse(), draft(CLAIM.replace('LARCH', 'the ELDER trial')))
        self.no_offer(warehouse(), draft(CLAIM.replace('above', 'below')))
        self.no_offer(warehouse(), draft(CLAIM.replace('7%', '19%')))
        self.no_offer(warehouse(), draft(CLAIM.replace('7%', '50%')))
        s = warehouse()
        s.docs['2']['title'] = 'A secondary analysis of the LARCH trial'
        self.no_offer(s)
        s = warehouse()
        s.docs['2']['abstract'] = 'Unrelated text.\n' + s.docs['2']['abstract']
        self.no_offer(s, status='invalid_source')
        s = warehouse()
        s.evidence.remove('2#a1')
        self.no_offer(s, status='invalid_source')

    def test_ambiguous_position_or_origin(self):
        self.no_offer(warehouse(extra=('Another registration', [ANCHOR.replace('91', '99'), UNRELATED])))
        s = warehouse(extra=('Another original report', [ANCHOR, METHOD]))
        self.no_offer(s, status='ambiguous')
        self.no_offer(warehouse(), draft() + [draft()[1]], 'ambiguous')
        s = warehouse()
        s.answer.append(deepcopy(s.answer[1]))
        self.assertEqual(run(s).log['semantic_position']['status'], 'proposed')
        self.no_offer(warehouse(), draft(RESULT), 'no_trigger')
        rows = draft()
        rows[1]['uses'] = ['U1', 'U3']
        self.no_offer(warehouse(), rows, 'no_trigger')

    def rejected(self, s, review, *, status='review_failed', rows=None, **kwargs):
        rows = rows or draft()
        r = run(s, rows, review=review, **kwargs)
        self.assertEqual(r.log['semantic_position']['status'], status)
        self.assertEqual(r.log['flags'][1], ['unlocated_number'])
        self.assertEqual(r.log['final_indices'], [1])
        self.assertEqual(list(r.raw), ['write', 'complete', 'condition_review', 'local', 'whole'])
        base = deliver(s, rows, BASE, None)
        self.assertEqual({k: v for k, v in r.raw.items() if k != 'condition_review'}, base.raw)
        self.assertEqual(r.wire, base.wire)

    def test_semantic_abstentions_and_incomplete_votes(self):
        # The wire can ask about a mismatch. A scripted negative is not model accuracy.
        for rows, check in ((draft(CLAIM.replace('sorting errors', 'scanner faults')), 'faithful_result'),
                            (draft(CLAIM.replace('workers', 'night workers')), 'overall_result'),
                            (draft(CLAIM.replace('sorting errors', 'repeated sorting errors')),
                             'same_analysis_and_measure')):
            def deny(data):
                v = approve(data)
                v['checks'][check] = False
                return v
            self.rejected(warehouse(), deny, rows=rows)
        for field in semantic._CHECKS:
            def partial(data):
                vote = approve(data)
                vote['checks'][field] = False
                return vote
            self.rejected(warehouse(), partial)
        self.rejected(warehouse(), lambda d: dict(approve(d), decision='abstain'), status='abstained')
        self.rejected(warehouse(), lambda d: dict(approve(d), rewrite=RESULT))
        self.rejected(warehouse(), lambda d: dict(approve(d), checks={}))
        self.rejected(warehouse(), approve, fail='condition_review')
        def timeout(data):
            raise TimeoutError()
        self.rejected(warehouse(), timeout)

    def test_proof_must_locate_result_and_scope_on_original_path(self):
        for change in (dict(qualifier='50 kg'), dict(definition='All enrolled workers'),
                       dict(qualifier='parcels below 50 kg'), dict(definition='invented above 50 kg')):
            self.rejected(warehouse(), lambda d: dict(approve(d), **change))
        for role in ('result', 'overall'):
            def transfer(d):
                vote = approve(d)
                vote[role] = dict(source=d['candidate']['definition'], quote=METHOD)
                return vote
            self.rejected(warehouse(), transfer)
        def incomplete_result(d):
            vote = approve(d)
            vote['result']['quote'] = '11% using paper'
            return vote
        self.rejected(warehouse(), incomplete_result)
        subgroup = RESULT.replace('Overall', 'In a subgroup')
        def bad_scope(d):
            result_id, = [k for k, v in d['original']['excerpts'].items() if v['text'] == subgroup]
            return dict(decision='propose', checks=dict.fromkeys(semantic._CHECKS, True),
                        result=dict(source=result_id, quote=subgroup),
                        overall=dict(source=d['original']['identity'], quote=SCOPE),
                        definition=METHOD, qualifier='parcels above 50 kg')
        self.rejected(warehouse(result=subgroup), bad_scope)

    def test_missing_scope_is_not_a_positive_witness(self):
        no_scope = 'This post hoc report of the LARCH trial studied scanner workflows.'
        no_total = RESULT.replace('Overall, sorting', 'Sorting')
        s = warehouse(scope=no_scope, result=no_total)
        def no_proof(data):
            found, = [k for k, v in data['original']['excerpts'].items() if v['text'] == no_total]
            return dict(decision='propose', checks=dict.fromkeys(semantic._CHECKS, True),
                        result=dict(source=found, quote=no_total),
                        overall=dict(source=data['original']['identity'], quote='the entire warehouse cohort'),
                        definition=METHOD, qualifier='parcels above 50 kg')
        self.rejected(s, no_proof)

    def test_veto_still_final_and_indices_unchanged(self):
        s = warehouse()
        for kw in (dict(local=[2]), dict(reject=[2])):
            r = run(s, **kw)
            self.assertEqual(r.log['semantic_position']['status'], 'proposed')
            self.assertEqual(r.log['final_indices'], [1])
            self.assertEqual(r.wire, deliver(s, draft(), BASE, None).wire)
        r = run(s, local=[1])
        self.assertEqual([c['index'] for c in r.data['whole']['answer']], [2])
        self.assertEqual(r.log['final_indices'], [2])
        for kw in (dict(local=[1], reject=[1]), dict(reject=[2, 2]), dict(safe=False),
                   dict(fail='duplicate'), dict(fail='local'), dict(fail='whole')):
            r = run(s, **kw)
            self.assertTrue(r.log['fallback'])
            self.assertEqual(r.answer, s.answer)

    def test_previous_flags_and_bytes(self):
        s = warehouse()
        for enabled in (None, False, True):
            r = deliver(s, draft(), enabled=enabled, settings=dict(semantic_position=False))
            ref = deliver(s, draft(), BASE, enabled)
            self.assertEqual(r.raw, ref.raw)
            self.assertEqual(r.wire, ref.wire)
            self.assertNotIn('semantic_position', r.log)
        for setting in (dict(guarded_position=True), dict(relation_completion=False),
                        dict(order='text_first'), dict(outcome_map='direct'), dict(evidence_rebind=True)):
            r = deliver(s, draft(), enabled=None, settings=dict(semantic_position=True, **setting))
            self.assertEqual(r.raw, {})
            self.assertTrue(r.log['fallback'])
