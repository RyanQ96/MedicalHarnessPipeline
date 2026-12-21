"""Synthetic-only tests; no repository data, index, models or network."""
from io import StringIO
import unittest

from scripts.benchmark_sources import annotated, demo, digest, report, resolve, trace_rows, write_exceptions


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.text = 'First.\nSecond. Third. First.'
        self.docs = {
            ('pmid', '12'): dict(pmid='12', pmcid='PMC45', abstract=self.text),
            ('pid', 'PMC45:7'): dict(pid='PMC45:7', pmcid='PMC45', pmid='12', text='Intro. Result.'),
        }
        self.source = dict(source_pmid='12', source_scope='First.\nSecond.',
                           scope_ids=['12#a0', '12#a1'], abstract_sha256=digest(self.text),
                           study_identifier_ids=['12#a2'], study_identifier_span='Third.')
        self.nugget = dict(id='n1', source_pmid='12', source_span='First.', source_span_ids=['12#a3'])
        self.gold = dict(qid='Q', pmids=['12'], sources=[self.source], nuggets=[self.nugget])
        self.w6 = dict(qid='PMT2_1', pmids=['12'], out_of_corpus_pmids=[], nuggets=[dict(id='n1')])

    def lookup(self, field, value):
        return self.docs.get((field, value))

    def check_rows(self):
        audit = report(annotated(self.gold, self.lookup, require_ids=True))
        return {r['target']: r for r in audit['records']}

    def test_newline_raw_exact_and_repeated_sentence_offsets(self):
        rows = self.check_rows()
        self.assertTrue(all(r['status'] == 'verified' for r in rows.values()))
        self.assertEqual(rows['scope:12']['notes'], ['raw_separator_preserved'])
        self.assertEqual(rows['n1']['offsets'], [(self.text.rindex('First.'), len(self.text))])

    def test_exact_join_is_not_a_contiguous_quote(self):
        self.source['source_scope'] = 'First. Second.'
        self.nugget.update(source_span='Second. First.', source_span_ids=['12#a1', '12#a3'])
        rows = self.check_rows()
        for name, note in [('scope:12', 'joined_whitespace'), ('n1', 'noncontiguous_join')]:
            self.assertEqual(rows[name]['notes'], [note])
            self.assertFalse(rows[name]['raw_exact'])
            self.assertTrue(rows[name]['joined_exact'])
            self.assertEqual(rows[name]['status'], 'joined_only')

    def test_bad_hash_id_and_identifier_all_survive(self):
        self.source.update(abstract_sha256='bad', scope_ids=['13#a0', '12#a100', 'broken'],
                           study_identifier_span='Second.')
        self.nugget['source_span_ids'] = []
        rows = self.check_rows()
        self.assertEqual(rows['source:12']['errors'], ['abstract_hash_mismatch'])
        self.assertEqual(rows['scope:12']['errors'], ['wrong_pmid:13#a0', 'missing_sentence:12#a100',
                                                       'invalid_id:broken'])
        self.assertEqual(rows['identifier:12']['errors'], ['id_text_mismatch'])
        self.assertEqual(rows['n1']['errors'], ['missing_ids'])

    def test_optional_hash_and_missing_abstract_are_distinct(self):
        del self.source['abstract_sha256']
        self.assertEqual(self.check_rows()['source:12']['status'], 'verified')
        del self.docs['pmid', '12']['abstract']
        self.assertEqual(self.check_rows()['n1']['errors'], ['missing_abstract'])
        self.docs['pmid', '12'] = {'ambiguous': 2}
        self.assertEqual(self.check_rows()['n1']['errors'], ['ambiguous_pmid'])

    def test_noncanonical_whitespace_is_not_an_exact_join(self):
        self.source['source_scope'] = 'First.   Second.'
        self.assertEqual(self.check_rows()['scope:12']['errors'], ['format_only'])

    def test_wrong_order_and_duplicate_are_not_evidence(self):
        for ids in (['12#a2', '12#a1'], ['12#a1', '12#a1']):
            self.nugget['source_span_ids'] = ids
            self.assertIn('unordered_or_duplicate_ids', self.check_rows()['n1']['errors'])

    def test_undeclared_nugget_and_missing_article(self):
        self.nugget['source_pmid'] = '99'
        row = self.check_rows()['n1']
        self.assertEqual(row['errors'], ['undeclared_nugget_pmid', 'missing_pmid', 'wrong_pmid:12#a3'])
        self.docs.clear()
        self.assertEqual(self.check_rows()['source:12']['errors'], ['missing_pmid'])

    def test_legacy_inline_source_requires_verbatim_substring(self):
        legacy = dict(qid='Q', pmids=['12'], source_pmid='12', source_scope='irst.', nuggets=[
            dict(id='n1', source_pmid='12', source_span='First. Second.'),
            dict(id='n2', source_pmid='12', source_span='Third!')])
        rows = list(annotated(legacy, self.lookup, require_ids=False))
        self.assertEqual(rows[1]['reconstructed'], 'irst.')
        self.assertEqual(rows[2]['errors'], ['format_only'])
        self.assertEqual(rows[3]['errors'], ['quote_mismatch'])

    def test_alternatives_are_or_of_complete_groups_not_pool_of_ids(self):
        trace = [('1.1', 'full', '12#a0 12#a20 / PMC45:7.s1')]
        batch = report(demo([self.w6], trace, self.lookup))
        row = batch['records'][-1]
        self.assertEqual(row['notes'], ['incomplete_alternative'])
        self.assertEqual(row['groups'][0]['parts'][1]['errors'], ['missing_sentence'])
        self.assertEqual(row['groups'][1]['parts'][0]['text'], 'Result.')
        self.assertEqual(batch['summary']['complete_groups'], 1)
        self.assertEqual(row['status'], 'verified')
        bad = [('1.1', 'full', '12#a0 12#a20 / PMC45:77.s1 12#a1')]
        row = list(demo([self.w6], bad, self.lookup))[-1]
        self.assertEqual(row['errors'], ['no_complete_group'])
        self.assertEqual(row['groups'][1]['parts'][0]['errors'], ['missing_pid'])

    def test_w6_crosswalk_and_identity(self):
        self.docs['pmid', '12']['pmcid'] = 'PMC46'
        self.assertEqual(resolve('PMC45:7.s0', self.lookup)['errors'], ['pmcid_crosswalk_mismatch'])
        self.docs['pmid', '12']['pmid'] = '13'
        self.assertEqual(resolve('12#a0', self.lookup)['errors'], ['wrong_pmid'])
        self.assertEqual(resolve('12#a0more', self.lookup)['errors'], ['invalid_id'])

    def test_trace_projection_and_unscored_no_lookup(self):
        self.w6.update(pmids=[], nuggets=[dict(id='n1'), dict(id='n2')])
        trace = StringIO('id\ttopic\tbasis\tspans\tother\n1.1\tignore\tpartial\t12#a0\tignore\n'
                         '1.2\tignore\tunknown\t-\tignore\n')
        batch = report(demo([self.w6], trace_rows(trace), lambda *_: self.fail('unexpected lookup')))
        self.assertEqual(batch['summary']['statuses'], {'unscored': 2})
        self.assertNotIn('ignore', str(batch))
        stream = StringIO()
        write_exceptions({'primary': {'demo': batch}}, stream)
        self.assertIn('PMT2_1\tn1\tunscored\tpartial', stream.getvalue())

    def test_reference_is_not_an_evidence_allowlist(self):
        self.w6.update(pmids=['50'], out_of_corpus_pmids=['50'])
        batch = report(demo([self.w6], [('1.1', 'full', '12#a0')], self.lookup))
        reference, row = batch['records']
        self.assertEqual(reference['status'], 'expected_missing')
        self.assertEqual(row['additional_pmids'], ['12'])
        self.assertEqual(row['status'], 'verified')

    def test_trace_missing_extra_duplicate(self):
        trace = [('1.2', 'full', '12#a0')]
        rows = list(demo([self.w6], trace, self.lookup))
        self.assertEqual(rows[-2]['errors'], ['unknown_trace_key'])
        self.assertEqual(rows[-1]['errors'], ['missing_trace'])
        trace = [('1.1', 'full', '12#a0')] * 2
        self.assertEqual(list(demo([self.w6], trace, self.lookup))[-1]['errors'], ['duplicate_trace_key'])


if __name__ == '__main__':
    unittest.main()
