"""J1 tests use fictional stockroom records only."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
import unittest

from medharness import corpus, export
from medharness.context_export import render_context


OLD = 'Damaged cartons declined with seal checks at the depot.'
LINE = 'METHODS: We studied Blue Harbor cartons.'
CLAIM = 'Blue Harbor cartons had less damage with seal checks.'


def digest(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    return sha256(value.encode()).hexdigest()


def stockroom():
    # No retrieval state, model, plan, grade, old votes or other data.
    return SimpleNamespace(question='Compare carton checks.', qid='toy', docs={}, spans={}, answer=[])


def add(s, key='A', *, line=LINE, old=OLD, claim=CLAIM, title='Packing audit', address=False):
    abstract = old + '\n' + line
    s.docs[key] = dict(key=key, pmid=key, title=title, abstract=abstract, authors=['Store Team'],
                       journal='Inventory', year='2031')
    for i, text in enumerate(corpus.sentences(abstract)):
        if i == 0 or address:
            sid = f'{key}#a{i}'
            s.spans[sid] = dict(id=sid, key=key, view='abstract', section='Abstract', text=text)
    s.answer.append(dict(text=claim, spans=[key+'#a0']))
    return s


class Context(unittest.TestCase):
    def verify(self, state, changes):
        prior = deepcopy(state)
        base = export.render(state, 'warehouse', 'j1')
        actual, audit = render_context(state, 'warehouse', 'j1')
        self.assertEqual(state, prior)
        self.assertEqual((actual, audit), render_context(state, 'warehouse', 'j1'))
        self.assertEqual(audit['version'], 'J1')
        self.assertEqual(audit['changed'], len(changes), audit['references'])
        self.assertEqual(audit['base_sha256'], digest(base))
        self.assertEqual(audit['row_sha256'], digest(actual))
        expected = deepcopy(base)
        chars = 0
        for old, ref, item in zip(base['references'], expected['references'], audit['references'], strict=True):
            key = item['key']
            self.assertEqual(item['old_sha256'], digest(old['ref_excerpt']))
            self.assertEqual(item['reference_id'], old['reference_id'])
            self.assertEqual(item['record_id'], old['record_id'])
            if key in changes:
                line = changes[key]
                addition = ' ... ' + line
                self.assertLessEqual(len(addition), 420)
                self.assertEqual(item['status'], 'appended')
                self.assertEqual(item['added_chars'], len(addition))
                abstract = state.docs[key]['abstract']
                self.assertEqual(abstract[item['start']:item['end']], line)
                self.assertEqual(abstract.index(line), abstract.rindex(line))
                self.assertEqual(item['sid'], f'{key}#a' + str(corpus.sentences(abstract).index(line)))
                self.assertIn(item['phrase'].casefold(), line.casefold())
                self.assertIn(item['phrase'].casefold(), state.answer[item['position']-1]['text'].casefold())
                ref['ref_excerpt'] += addition
                chars += len(addition)
            else:
                self.assertEqual(item['status'], 'unchanged')
                self.assertEqual(item['added_chars'], 0)
                self.assertIsNone(item['sid'])
            self.assertEqual(item['new_sha256'], digest(ref['ref_excerpt']))
        self.assertEqual(chars, audit['added_chars'])
        self.assertEqual(json.dumps(expected, ensure_ascii=False), json.dumps(actual, ensure_ascii=False))
        return audit['references']

    def test_locate_name_without_materializing_new_span(self):
        s = add(stockroom())
        r = self.verify(s, {'A': LINE})[0]
        self.assertEqual(r['phrase'], 'Blue Harbor')
        self.assertNotIn('A#a1', s.spans)
        self.verify(add(stockroom(), address=True), {'A': LINE})

    def test_population_intervention_and_endpoint(self):
        for line, claim in [
            ('We enrolled night shift packers handling cartons.',
             'Night shift packers handling cartons saw fewer failures.'),
            ('The intervention was double wall lining for cartons.',
             'Double wall lining for cartons lowered damage.'),
            ('The primary endpoint was seal rupture in cartons.',
             'Fewer cases of seal rupture in cartons were reported.'),
            ('We conducted the ATLAS study of cartons.', 'ATLAS found damage in fewer cartons.')]:
            with self.subTest(line=line):
                self.verify(add(stockroom(), line=line, claim=claim), {'A': line})

    def test_per_article_not_per_answer_and_position_provenance(self):
        s = add(stockroom(), key='Z')
        line = 'We studied East Wharf cartons.'
        add(s, key='B', line=line, claim='East Wharf cartons had less damage.')
        s.answer.append(deepcopy(s.answer[0]))
        s.answer.append(dict(text='Both reports observed less damage.', spans=['B#a0', 'Z#a0']))
        rows = self.verify(s, {'Z': LINE, 'B': line})
        self.assertEqual([i['positions'] for i in rows], [[1, 3, 4], [2, 4]])
        self.assertEqual([i['key'] for i in rows], ['Z', 'B'])

    def test_mixed_source_and_other_claim_are_not_a_licence(self):
        s = add(stockroom(), key='X')
        add(s, key='Y', claim='Cartons suffered less damage.')
        s.answer[0]['spans'].append('Y#a0')
        self.verify(s, {})
        s.answer[0]['spans'] = ['X#a0']
        self.verify(s, {'X': LINE})

    def test_no_cross_report_borrowing_or_question_trigger(self):
        s = add(stockroom(), claim='Cartons showed less damage.')
        s.question = 'Did Blue Harbor cartons show less damage?'
        add(s, key='B', line='We studied East Wharf cartons.')
        self.verify(s, {})

    def test_identifiers_and_numbers_are_not_seeds(self):
        for text in ['2031', '12345', 'two', 'the control group', 'the randomized trial', 'the study']:
            self.verify(add(stockroom(), line=f'We studied {text} cartons.',
                            claim=f'Fewer damaged {text} cartons.'), {})

    def test_no_existing_bibliography_or_excerpt_phrases(self):
        self.verify(add(stockroom(), title='Blue Harbor packing'), {})
        self.verify(add(stockroom(), old='Damage decreased in Blue Harbor cartons.'), {})
        s = add(stockroom(), address=True)
        s.answer[0]['spans'].append('A#a1')
        self.verify(s, {})
        s = add(stockroom())
        s.docs['A']['authors'] = ['Blue Harbor']
        self.verify(s, {})

    def test_same_paper_other_study_subgroup_or_conflict(self):
        for line in [
            'In another study we enrolled Blue Harbor cartons.',
            'We enrolled Blue Harbor cartons in a subgroup.',
            'We studied the Blue Harbor cartons from an earlier trial.',
            'We studied Blue Harbor cartons but the effect was reversed.',
            'We studied Blue Harbor cartons for the sponsor.',
            'Disclosure: We studied Blue Harbor cartons.',
            'We studied Blue Harbor cartons with competing interests.',
            'We did not test Blue Harbor cartons.',
            'Blue Harbor cartons were considered common.',
            'We studied South Harbor cartons.',
            'We studied Blue Harbor cartons from outlying depots.',
            'We studied Blue Harbor cartons in 2040.',
            'We studied Blue Harbor cartonsets.',
        ]:
            with self.subTest(line=line):
                self.verify(add(stockroom(), line=line), {})

    def test_surrounding_conflict_and_scope_do_not_disappear_at_sentence_boundary(self):
        for line in [
            'DISCLOSURES: Funding ended. We studied Blue Harbor cartons.',
            'BACKGROUND: Earlier work described depots. We studied Blue Harbor cartons.',
            'We studied Blue Harbor cartons. Other reports also studied Blue Harbor cartons.',
            'We studied Blue Harbor cartons. We studied Red Harbor cartons.',
            'We studied Blue Harbor cartons for the first year.',
            'We studied Blue Harbor cartons after this trial.',
        ]:
            with self.subTest(line=line):
                self.verify(add(stockroom(), line=line), {})

    def test_partial_name_does_not_establish_a_different_site(self):
        self.verify(add(stockroom(), line='We studied East Harbor cartons.',
                        old='East and West sites checked cartons.', claim='West Harbor cartons improved.'), {})

    def test_original_report_has_a_competing_named_site(self):
        for old in ['The Red Harbor cartons saw fewer defects.',
                    'Shipments from Black Bay with cartons arrived in April.',
                    'Red Harbor cartons arrived undamaged.']:
            self.verify(add(stockroom(), old=old), {})

    def test_generic_direction_alone_is_not_identity(self):
        self.verify(add(stockroom(), line='We measured lower damage in cartons.',
                        old='Damage in cartons was assessed.', claim='There was lower damage in cartons.'), {})

    def test_matching_name_alone_is_not_enough(self):
        self.verify(add(stockroom(), old='Losses fell significantly.'), {})
        self.verify(add(stockroom(), line='We studied Blue Harbor pallets.'), {})
        self.verify(add(stockroom(), line='We studied Blue Harbor crates.',
                        old='Crates were checked at both sites.'), {})

    def test_multiple_and_repeated_sentences(self):
        for extra in [LINE, 'We enrolled Blue Harbor cartons.']:
            item = self.verify(add(stockroom(), line=LINE+'\n'+extra), {})[0]
            self.assertEqual(item['reason'], 'ambiguous')
            self.assertEqual(item['candidate_count'], 2)

    def test_invalid_text_and_ellipsis(self):
        for line in [LINE[:-1], LINE + ' we added a second observation.', LINE.replace(' ', '\u200b', 1),
                     LINE[:-1]+'...', LINE[:-1]+'…', LINE[:-1]+' ... details.', LINE[:-1]+'\x00.']:
            self.verify(add(stockroom(), line=line), {})

    def test_existing_coordinates_must_match(self):
        for sid in ['A#a1', 'A#a0']:
            for name, value in [('key', 'alien'), ('view', 'title'), ('section', 'other'),
                                ('text', 'different'), ('id', 'A#a88')]:
                if sid == 'A#a0' and name == 'key':
                    continue  # export.render itself needs a real source key
                s = add(stockroom(), address=True)
                s.spans[sid][name] = value
                self.verify(s, {})

    def test_only_existing_abstract(self):
        for field, replacement in [('pmid', 'wrong'), ('key', 'wrong'), ('abstract', '')]:
            s = add(stockroom())
            s.docs['A'][field] = replacement
            self.verify(s, {})
        s = add(stockroom(), line='Not relevant.')
        s.docs['A']['passages'] = {'p1': {'text': LINE}}
        self.verify(s, {})

    def test_character_limit_includes_separator_no_byte_limit(self):
        for n in [415, 416]:
            name = 'Å' * (n - len('We studied  cartons.'))
            line = f'We studied {name} cartons.'
            self.assertEqual(len(line), n)
            s = add(stockroom(), line=line, claim=f'{name} cartons had fewer defects.')
            self.verify(s, {'A': line} if n == 415 else {})

    def test_singleton_veto_does_not_change_other_articles(self):
        s = add(stockroom(), 'Z', line=LINE + '\n' + LINE)
        add(s, 'A', address=True)
        entries = self.verify(s, {'A': LINE})
        self.assertEqual([x['status'] for x in entries], ['unchanged', 'appended'])

    def test_identity_is_not_coverage_of_an_unrelated_claim(self):
        # The locator can be real even when the old answer overstates a quantity.
        # J1 must not change the old assertion or claim to have verified it.
        s = add(stockroom(), claim='Blue Harbor cartons had 77 fewer failures.')
        entry = self.verify(s, {'A': LINE})[0]
        self.assertEqual(entry['reason'], 'literal_locator')
        self.assertNotIn('77', s.docs['A']['abstract'])
        self.assertNotIn('supported', entry)

    def test_no_switch_or_metadata_contamination(self):
        s = add(stockroom(), address=True)
        old = export.render(s, 'A', 'B')
        changed, audit = render_context(s, 'A', 'B')
        self.assertEqual(audit['changed'], 1)
        self.assertEqual(list(old), list(changed))
        self.assertEqual(export.render(s, 'A', 'B'), old)
        self.assertEqual(render_context(s, 'C', 'D')[0]['references'], changed['references'])
        self.assertNotIn('ledger', changed)

    def test_empty(self):
        self.verify(stockroom(), {})


if __name__ == '__main__':
    unittest.main()
