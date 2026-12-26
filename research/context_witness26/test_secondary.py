"""S17c: candidate availability is not evidence of scientific correctness."""
import unittest
from research.context_witness26.test_context import (
    A, B, METHOD, article, design_article, fixture, propose, request, validate,
)


ANALYSIS = 'In a post hoc analysis we examined subgroups by training and experience.'
RESULT = 'Overall, the score was 14 on amber and 23 on slate.'
CLAIM = ('The VELVET trial enrolled adults with a baseline index of 47% or less; '
         'the score was 14 on amber and 23 on slate.')


def example(result=RESULT, analysis=ANALYSIS, claim=CLAIM, method=METHOD, *,
            randomized=True, linked=True, note='Separate estimates are also shown.'):
    origin = article(A, 'VELVET', ['The VELVET trial compared amber with slate.', analysis,
                                  result, note], 2, 4, [2, 3] if linked else [2])
    donor = design_article(method=method, extra=[
        'The score was lower among those receiving amber than among those receiving slate.'])
    if randomized:
        donor[0]['pub_types'].append('Randomized Controlled Trial')
    return fixture(origin=origin, design=donor, claim=claim)


class Secondary(unittest.TestCase):
    def test_visible_caution_not_answer(self):
        s, w = example()
        audit = propose(s, w)
        self.assertEqual(audit['status'], 'pending_semantic_review', audit)
        offer, = audit['proposals']
        self.assertEqual(offer['population_sources'], [A+'#a2'])
        sent = request(s, w, 2)
        self.assertEqual(sent[1]['excerpts'][A+'#a1']['text'], ANALYSIS)
        self.assertNotIn(A+'#a3', sent[1]['excerpts'])
        self.assertNotIn(B+'#a2', sent[1]['excerpts'])
        proof = dict(case=sent[1]['case'], identity='match', field='match', population='match',
                     observation=A+'#a2', attribution=A+'#a0', registration=B+'#a1',
                     enrollment=B+'#a0', analyzed_population=A+'#a2',
                     sentence_phrase='baseline index of 47% or less', method_phrase='baseline index ≤47%')
        result = validate(s, w, 2, sent, proof)
        self.assertEqual((result['status'], result['admission']), ('review_recorded', 'not_run'))
        for delta in [dict(analyzed_population=A+'#a1'), dict(population='unknown'),
                      dict(identity='conflict'), dict(field='unknown')]:
            self.assertEqual(validate(s, w, 2, sent, dict(proof, **delta))['status'], 'abstain')

    def test_restricted_result(self):
        for text in ['In one subgroup, the score was 14 on amber and 23 on slate.',
                     'Overall, the score among those enrolled was 14 on amber and 23 on slate.',
                     'Overall, the score in women was 14 on amber and 23 on slate.',
                     'The score was 14 on amber and 23 on slate.',
                     'Overall survival was 14 on amber and 23 on slate.']:
            with self.subTest(result=text):
                self.assertIsNone(request(*example(result=text), 2))

    def test_unlinked_or_conflicting(self):
        for args in [dict(randomized=False), dict(linked=False),
                     dict(note='Only 91 attended.'), dict(note='An additional site was excluded.'),
                     dict(note='Both trials contributed.'), dict(note='Results were pooled.'),
                     dict(note='A post hoc analysis was also done.'),
                     dict(analysis='In post hoc subgroups we included adults with complete data.'),
                     dict(analysis='We used a post hoc analysis.'),
                     dict(method=METHOD.replace('≤', '>')), dict(method=METHOD.replace('≤', '<')),
                     dict(claim=CLAIM.replace('enrolled', 'reported results for')),
                     dict(claim=CLAIM.replace('adults', 'women')),
                     dict(claim=CLAIM.replace('14', '15'))]:
            with self.subTest(args=args):
                self.assertIsNone(request(*example(**args), 2))

    def test_second_variable_and_unit(self):
        claim = CLAIM.replace('a baseline index of 47% or less', 'age at least 28 years')
        method = METHOD.replace('a baseline index ≤47%', 'age ≥28 years')
        self.assertIsNotNone(request(*example(claim=claim, method=method), 2))
        self.assertIsNone(request(*example(claim=claim, method=method.replace('years', 'months')), 2))
