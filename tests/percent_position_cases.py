"""Imported only by the isolated runner after checking the preceding repair."""
from __main__ import PREVIOUS, deliver
import unittest

import medharness
from medharness import semantic_position as semantic
from tests.semantic_position_cases import ANCHOR, RESULT, SCOPE, UNRELATED, approve, draft, run, warehouse


def previous(s, rows, **kw):
    # full_writer itself is pinned by the runner, swap only its opt-in import.
    try:
        medharness.semantic_position = PREVIOUS
        return run(s, rows, review=None, **kw)
    finally:
        medharness.semantic_position = semantic


def example(source_bound='37% or less', claim_bound='at most 37%'):
    method = ('Methods: We randomly assigned 1,480 workers with a baseline sorting load of '
              + source_bound + ' in a 2:1 ratio to scanners or paper.')
    qualifier = 'baseline sorting load of ' + claim_bound
    claim = 'For workers with a ' + qualifier + ', LARCH reported errors in 7% with scanners versus 11% with paper.'
    s = warehouse(method=method)
    s.question = 'Which warehouse workflow reduced sorting errors?'
    return s, draft(claim), method, qualifier


def proof(method, qualifier):
    return lambda d: dict(approve(d), definition=method, qualifier=qualifier)


class PercentPosition(unittest.TestCase):
    def test_pinned_failure(self):
        s, rows, method, qualifier = example()
        old = previous(s, rows)
        self.assertEqual(old.log['semantic_position']['flagged'], [dict(position=2, stage='definition')])
        self.assertNotIn('condition_review', old.raw)
        self.assertEqual(old.log['flags'][1], ['unlocated_number'])
        self.assertEqual(old.log['final_indices'], [1])
        self.assertEqual(PREVIOUS._quantities('37% or less'), PREVIOUS._quantities('37% or more'))
        self.assertEqual(PREVIOUS._quantities('37% or more'), PREVIOUS._quantities('37%'))
        self.assertNotEqual(semantic._quantities('37% or less'), semantic._quantities('37% or more'))
        self.assertNotEqual(semantic._quantities('37% or less'), semantic._quantities('37%'))
        r = run(s, rows, proof(method, qualifier))
        self.assertEqual(r.log['final_indices'], [1, 2])

    def test_comparison_direction_and_inclusion(self):
        groups = [
            ('≤43.5%', '<= 43.5%', 'at most 43.5%', '43.5% or less', '43.5% or lower',
             '43.5 percent or below', 'no more than 43.5%', 'less than or equal to 43.5%'),
            ('≥43.5%', '>=43.5%', 'at least 43.5%', '43.5% or more', '43.5% or higher',
             '43.5% or greater', 'no less than 43.5%', 'greater than or equal to 43.5%'),
            ('<43.5%', 'below 43.5%', 'less than 43.5%'),
            ('>43.5%', 'above 43.5%', 'greater than 43.5%'),
            ('43.5%',),
        ]
        distinct = set()
        for group in groups:
            reference = semantic._quantities(group[0])
            self.assertEqual(len(reference), 1)
            distinct.add(next(iter(reference)))
            for form in group:
                self.assertEqual(semantic._quantities(form), reference, form)
        self.assertEqual(len(distinct), len(groups))

    def test_reconstruction_votes_and_export(self):
        for left, right in [('61% or more', '≥61%'), ('≤42.5%', '42.5% or less'),
                            ('less than 13%', '<13%'), ('>58%', 'above 58%')]:
            with self.subTest(left=left):
                s, rows, method, qualifier = example(left, right)
                review = proof(method, qualifier)
                r = run(s, rows, review)
                old = previous(s, rows)
                audit, raw = semantic.reconstruct(s, dict(sentences=rows))
                self.assertEqual(audit['status'], 'offered')
                self.assertEqual(raw, r.raw['condition_review'])
                self.assertEqual(list(r.raw), ['write', 'complete', 'condition_review', 'local', 'whole'])
                self.assertEqual(r.log['collapsed_uses_positions'], [2])
                self.assertEqual(r.log['semantic_position']['status'], 'proposed')
                self.assertEqual(r.log['final_indices'], [1, 2])
                self.assertEqual(r.log['flags'], [[], []])
                for tag in ('write', 'complete'):
                    self.assertEqual(r.raw[tag], old.raw[tag])
                self.assertEqual(r.answer[1]['text'], rows[1]['text'])
                self.assertNotIn(UNRELATED, raw.decode())
                for cases in (r.data['local']['cases'], r.data['whole']['answer']):
                    case, = [c for c in cases if c['index'] == 2]
                    self.assertCountEqual([v['text'] for v in case['excerpts'].values()],
                                          [RESULT, SCOPE, method, ANCHOR])
                self.assertEqual(r.row['references'][2]['ref_excerpt'], method + ' ... ' + ANCHOR)
                self.assertEqual(r.row['sentences'][1]['sentence2']['supported_citations'], ['2', '3'])
                self.assertNotIn(UNRELATED, r.wire.decode())
                for veto in (dict(local=[2]), dict(reject=[2])):
                    self.assertEqual(run(s, rows, review, **veto).wire, old.wire)

    def test_independent_question_and_definition(self):
        method = 'Eligibility required a warehouse fill fraction of at least 64%.'
        result = 'For the entire cohort, misrouting affected 4% of scanner users and 8% of paper users.'
        s = warehouse(method=method, result=result)
        s.question = 'How often did operators misroute packages in high-occupancy warehouses?'
        qualifier = 'warehouse fill fraction of 64% or greater'
        rows = draft(f'With a {qualifier}, misrouting affected 4% with scanners and 8% with paper.')

        def vote(data):
            excerpts = data['original']['excerpts']
            source, = [k for k, v in excerpts.items() if v['text'] == result]
            return dict(decision='propose', checks=dict.fromkeys(semantic._CHECKS, True),
                        result=dict(source=source, quote=result),
                        overall=dict(source=source, quote='the entire cohort'),
                        definition=method, qualifier=qualifier)

        r = run(s, rows, vote)
        self.assertEqual(r.log['final_indices'], [1, 2])
        self.assertNotIn(s.question, r.raw['condition_review'].decode())
        self.assertEqual(r.row['references'][2]['ref_excerpt'], method + ' ... ' + ANCHOR)

    def refused(self, s, rows, method, qualifier, **kw):
        r = run(s, rows, proof(method, qualifier), **kw)
        self.assertEqual(r.log['flags'][1], ['unlocated_number'])
        self.assertEqual(r.log['final_indices'], [1])
        self.assertNotIn('condition_review', r.raw)
        self.assertEqual(r.wire, previous(s, rows, **kw).wire)

    def test_no_numeric_or_direction_shortcut(self):
        for left, right in [('39%', '39%'), ('39% or less', '39%'), ('39%', 'at least 39%'),
                            ('39% or less', '39% or more'), ('39% or greater', 'at most 39%'),
                            ('>39%', '≥39%'), ('<39%', '39% or less'), ('39% or less', '>39%'),
                            ('39% or less', 'not at most 39%'), ('39% or more', 'at least 39% or less'),
                            ('39% or less', '39% or less or more'), ('139% or more', '≥139%')]:
            with self.subTest(left=left, right=right):
                self.refused(*example(left, right))
        s, rows, method, qualifier = example()
        self.refused(s, rows, method, qualifier, edit=rows[1]['text'].replace('at most ', ''))

    def test_allocation_before_enrollment_count(self):
        _, rows, method, qualifier = example()
        for plan in ('in a 1:1 ratio', 'in a ratio of 3 to 2'):
            text = method.replace(' in a 2:1 ratio', '').replace('assigned', f'assigned, {plan},')
            r = run(warehouse(method=text), rows, proof(text, qualifier))
            self.assertEqual(r.log['final_indices'], [1, 2])
            self.assertEqual(r.row['references'][2]['ref_excerpt'], text + ' ... ' + ANCHOR)

    def test_no_mixed_findings_or_proportions(self):
        _, rows, method, qualifier = example()
        for bad in (
            method.replace('We randomly assigned', 'We observed'),
            'A baseline sorting load of 37% or less was common.',
            'Enrolled workers had sorting errors in 37% or less of shifts.',
            'Eligibility was not based on a sorting load of 37% or less.',
            'We enrolled workers with a baseline sorting load of 37% or less and 19% reported delays.',
            'Eligibility required a baseline sorting load of 37% or less, and seven errors occurred.',
            'We enrolled workers with a baseline sorting load of 37% or less, and 16 boxes broke.',
            'We enrolled workers with a baseline sorting load of 37% or less, risk ratio 1.2.',
            'We enrolled workers with a baseline sorting load of 37% or less or 51% or more.',
        ):
            with self.subTest(method=bad):
                self.refused(warehouse(method=bad), rows, bad, qualifier)

    def test_all_true_cannot_authorize_clipped_quotes(self):
        for left, right in [('37% or less', 'at most 37%'), ('at most 37%', '37% or less')]:
            s, rows, method, qualifier = example(left, right)
            for definition, phrase in (
                (method[:method.index('37%') + 3], qualifier), ('37% or less', qualifier),
                (method.replace('or less', 'or more').replace('at most', 'at least'), qualifier),
                (method, 'baseline sorting load of 37%'), (method, 'sorting load of ' + right),
                (method, right), (method, 'load of ' + right), (method, '37%')):
                with self.subTest(definition=definition, phrase=phrase):
                    r = run(s, rows, proof(definition, phrase))
                    self.assertEqual(r.log['semantic_position']['status'], 'review_failed')
                    self.assertEqual(r.log['final_indices'], [1])
                    self.assertEqual(r.wire, previous(s, rows).wire)

    def test_all_true_cannot_move_bound_to_another_measure(self):
        s, rows, method, qualifier = example()
        for replacement in ('sorting load', 'baseline scanner uptime', 'sorting error rate',
                            'average sorting load', 'sorting errors were'):
            with self.subTest(replacement=replacement):
                phrase = qualifier.replace('baseline sorting load', replacement)
                changed = draft(rows[1]['text'].replace(qualifier, phrase))
                r = run(s, changed, proof(method, phrase))
                self.assertEqual(r.log['final_indices'], [1])
                self.assertEqual(r.wire, previous(s, changed).wire)

    def test_design_and_planned_amount_are_context_only(self):
        _, rows, _, qualifier = example()
        for phase, amount in [('2b', '125 mg'), ('4', '8 mL')]:
            text = (f'METHODS: In a phase {phase} trial, we randomly assigned 642 workers with '
                    'a baseline sorting load of 37% or less to receive scanner labels '
                    f'with a dose of {amount} of ink or paper labels.')
            s = warehouse(method=text)
            ballot = proof(text, qualifier)
            r = run(s, rows, ballot)
            audit, wire = semantic.reconstruct(s, dict(sentences=rows))
            self.assertEqual(audit['status'], 'offered')
            self.assertEqual(wire, r.raw['condition_review'])
            self.assertEqual(r.log['final_indices'], [1, 2])
            self.assertEqual(r.row['references'][2]['ref_excerpt'], text + ' ... ' + ANCHOR)
            self.assertNotIn(amount, r.answer[1]['text'])
            for veto in (dict(local=[2]), dict(reject=[2])):
                self.assertEqual(run(s, rows, ballot, **veto).log['final_indices'], [1])
            for bad in (text.replace('METHODS:', 'BACKGROUND:'),
                        text.replace('randomly assigned', 'enrolled'),
                        text.replace('to receive', 'who received'),
                        text.replace('a dose', 'a median dose'),
                        text.replace('a dose', 'an actual dose'),
                        text.replace('a dose', 'a cumulative dose'),
                        text.replace('a dose', 'a measured level'),
                        text.replace('37% or less', '37% or more'),
                        text.replace('37% or less', '37%'),
                        text.replace('37% or less', '37% or less and 18 delays'),
                        text[:-1] + ', and three errors occurred.',
                        text[:-1] + ', with 5 incidents.',
                        text[:-1] + ' (95% CI 3-8).'):
                with self.subTest(bad=bad):
                    self.refused(warehouse(method=bad), rows, bad, qualifier)

    def test_definition_never_licenses_the_planned_amount_as_a_result(self):
        _, rows, _, qualifier = example()
        method = ('Methods: We randomly allocated 533 workers with a baseline sorting load '
                  'of 37% or less to receive scanners with a dose of 26 mg of ink or paper.')
        rows[1]['text'] = rows[1]['text'].replace('7% with scanners', '26% with scanners')
        self.refused(warehouse(method=method), rows, method, qualifier)

    def test_no_drift_for_prior_non_percentage_offer_or_disabled_repair(self):
        s, rows = warehouse(), draft()
        try:
            medharness.semantic_position = PREVIOUS
            old = run(s, rows)
        finally:
            medharness.semantic_position = semantic
        live = run(s, rows)
        self.assertEqual(live.raw, old.raw)
        self.assertEqual(live.wire, old.wire)
        s, rows, _, _ = example()
        off = deliver(s, rows, enabled=None, settings=dict(semantic_position=False))
        self.assertEqual(off.raw, previous(s, rows).raw)
        self.assertEqual(off.wire, previous(s, rows).wire)
