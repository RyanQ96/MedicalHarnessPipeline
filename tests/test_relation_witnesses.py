"""Only fabricated papers and scripted replies. No snapshot, model or socket."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from medharness import _writer_contract as protocol, export, full_writer, relation_witnesses as rw
from medharness.pipeline import Harness, State


P1 = dict(enabled=True, order='uses_first', revision='preserve_explicit')
SUMMARY = 'Relapse rose in Moss but fell in Oak and Pine.'
OVERREACH = 'All trials found a reduction in relapse.'
POOLED = 'The pooled analysis found no significant difference in relapse between strata.'


def fixture():
    state = State('synthetic', 'Compare relapse across studies.')
    for i, (name, change) in enumerate((('Oak', 'fell'), ('Pine', 'fell'), ('Moss', 'rose'),
                                        ('Cedar', 'fell')), 1):
        key = str(i)
        code = f'NCT{i:08d}'
        texts = [f'Relapse {change} in {name}.', 'Relapse was assessed in adults.', f'Registered as {code}.']
        state.docs[key] = dict(key=key, pmid=key, title=name, abstract=' '.join(texts), year=2010)
        ids = [key + '#a' + str(j) for j in range(len(texts))]
        for sid, text in zip(ids, texts):
            state.spans[sid] = dict(id=sid, key=key, view='abstract', section='Abstract', text=text)
        state.events.append(dict(stage='study_map', key=key, sources=ids, name=name,
                                 registrations={code: [ids[2]]}, edges=dict(population=[ids[1]]),
                                 findings=[dict(result=[ids[0]]), dict(result=[ids[1]])]))
        state.answer.append(dict(text=texts[0], spans=ids[:2]))
        state.evidence.extend(ids[:2])
    # A paraphrase with an upstream scope error and only a single report.
    state.answer.append(dict(text=OVERREACH, spans=['1#a0']))
    state.events.append(dict(stage='scope_pool'))
    return state


def labels(s):
    payload, aliases, _ = full_writer.project(s)
    return {v['card']: k for k, v in rw.index(s, payload, aliases)[0].items()}


def synthesis(s, ids=('U3', 'U1', 'U2'), text=SUMMARY):
    choices = labels(s)
    return dict(witnesses=[choices[x] for x in ids], outcome='Relapse', text=text)


def user(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


class Relations(unittest.TestCase):
    def exercise(self, s, sentences, *, options=None, reject=(), unsafe=False, drop=(), edits=None,
                 limited=None, via_run=False, shared=None):
        calls = {}
        h = object.__new__(Harness)
        cfg = dict(P1, relation_witnesses=True)
        cfg.update(options or {})
        h.cfg = dict(full_writer=cfg)

        def backend(tag, raw):
            self.assertNotIn(tag, calls)
            calls[tag] = raw
            data = user(raw)
            if tag == 'write':
                value = dict(sentences=sentences)
            elif tag == 'complete':
                value = {row['position']: (edits or {}).get(row['position'], row['draft'])
                         for row in data['positions']}
            elif tag == 'local':
                value = dict(sentences=[dict(index=row['index'], supported=row['index'] not in drop, defect='')
                                        for row in data['cases']])
            else:
                self.assertEqual(tag, 'whole')
                value = dict(reject=list(reject), residual_safe=not unsafe, defect='')
            return dict(value=value, prompt=200, completion=80, finish='length' if limited == tag else 'stop')

        with patch.object(full_writer, 'HTTPConnection', side_effect=AssertionError('network forbidden')):
            if via_run:
                h.initial = lambda *args: (s, False)
                h.finish_initial = lambda state, _: state
                with patch.object(full_writer, '_local', side_effect=lambda _, role, raw: backend(
                        ('write', 'complete', 'local', 'whole')[len(calls)], raw)):
                    self.assertIs(h.run(s.qid, s.question), s)
            else:
                full_writer.deliver(h, s, backend=backend, shared_write=shared)
        self.assertEqual(s.events[-1]['attempts'], len(calls))
        return calls, s.events[-1], export.render(s, 'fixture', 'replay')

    def test_run_order_revision_local_whole_and_real_export(self):
        s = fixture()
        original = deepcopy(s.answer)
        revised = 'Relapse rose in Moss, whereas it fell in Oak and Pine.'
        calls, log, row = self.exercise(s, [synthesis(s), dict(uses=['U1', 'U5'], text='Relapse fell in Oak.')],
                                        edits={'sentence1': revised}, via_run=True)
        self.assertEqual(list(calls), ['write', 'complete', 'local', 'whole'])
        self.assertFalse(log['fallback'])
        self.assertEqual(log['uses'], [['U3', 'U1', 'U2'], ['U1', 'U5']])
        audit = log['relation_witnesses']['positions']
        self.assertEqual(len(audit), 1)
        self.assertEqual([x['report'] for x in audit[0]['sides']], ['3', '1', '2'])
        spans = [k for j in [2, 0, 1] for k in original[j]['spans']]
        self.assertEqual(log['first_draft'][0], dict(text=SUMMARY, spans=spans))
        self.assertEqual(s.answer[0], dict(text=revised, spans=spans))
        self.assertEqual(s.answer[1]['spans'], original[0]['spans'])
        self.assertEqual(len(user(calls['complete'])['positions'][0]['excerpts']), 6)
        case = user(calls['local'])['cases'][-1]
        self.assertEqual(case, user(calls['whole'])['answer'][0])
        self.assertEqual({log['aliases'][k] for k in case['excerpts']}, set(spans))
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2', '3'])
        self.assertEqual(row['sentences'][1]['sentence2']['supported_citations'], ['2'])
        self.assertEqual([r['record_id'] for r in row['references']], ['PMID: 3', 'PMID: 1', 'PMID: 2'])
        self.assertEqual(row['references'][1]['ref_excerpt'], 'Relapse fell in Oak. ... Relapse was assessed in adults.')
        self.assertFalse(export.verbatim_issues(s))
        self.assertNotIn('NCT', json.dumps(row))
        self.assertTrue(all(b'NCT' not in raw for raw in calls.values()))

    def test_four_reports_no_fixed_three_ceiling(self):
        s = fixture()
        _, log, _ = self.exercise(s, [synthesis(s, ('U4', 'U2', 'U3', 'U1'),
                                                'Relapse fell in Cedar, Pine and Oak but rose in Moss.')])
        self.assertEqual(log['uses'], [['U4', 'U2', 'U3', 'U1']])

    def test_pooled_one_paper_and_unchanged_downstream_wire(self):
        s = fixture()
        s.docs['4'].update(pub_types=['Meta-Analysis'], abstract=POOLED)
        s.spans['4#a0']['text'] = POOLED
        s.answer[3] = dict(text=POOLED, spans=['4#a0'])
        ordinary = [dict(uses=['U4'], text=POOLED)]
        old, _, control = self.exercise(deepcopy(s), ordinary, options={'relation_witnesses': False})
        calls, log, row = self.exercise(s, ordinary)
        self.assertTrue(log['relation_witnesses']['enabled'])
        self.assertFalse(any(k.startswith('U4:') for k in log['relation_witnesses']['options']))
        self.assertNotEqual(old['write'], calls['write'])
        for tag in ('complete', 'local', 'whole'):
            self.assertEqual(old[tag], calls[tag])
        self.assertEqual(row, control)
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1'])
        self.assertFalse(log['fallback'])

    def test_no_unlock_wires_match_original(self):
        s = fixture()
        s.events[0]['registrations'] = {}
        s.events[1]['registrations'] = {}
        row = [dict(uses=['U2'], text=s.answer[1]['text'])]
        old, _, baseline = self.exercise(deepcopy(s), row, options={'relation_witnesses': False})
        calls, log, delivery = self.exercise(s, row)
        self.assertFalse(log['relation_witnesses']['enabled'])
        self.assertEqual(old, calls)
        self.assertEqual(baseline, delivery)

    def test_structural_negatives_and_no_use_of_late_events(self):
        for case in ('method', 'unknown', 'broken', 'multi', 'other_paper', 'missing_window',
                     'review', 'protocol', 'post_pool', 'title', 'duplicate_map', 'error'):
            with self.subTest(case=case):
                s = fixture()
                e = s.events[0]
                if case == 'method':
                    e['edges']['intervention'] = ['1#a0']
                elif case == 'unknown':
                    e['registrations'] = {}
                elif case == 'broken':
                    s.spans['1#a2']['text'] = 'No identity.'
                elif case == 'multi':
                    e['registrations']['NCT99999999'] = ['1#a2']
                    s.spans['1#a2']['text'] += ' NCT99999999'
                elif case == 'other_paper':
                    e['registrations'] = {'NCT00000002': ['2#a2']}
                    e['sources'].append('2#a2')
                elif case == 'missing_window':
                    e['sources'] = e['sources'][1:]
                elif case in ('review', 'protocol'):
                    s.docs['1']['pub_types'] = ['Review' if case == 'review' else 'Clinical Trial Protocol']
                elif case == 'post_pool':
                    s.events.append(s.events.pop(0))
                elif case == 'title':
                    s.spans['1#a0']['view'] = 'title'
                elif case == 'duplicate_map':
                    s.events.insert(0, deepcopy(e))
                else:
                    e['error'] = 'failed'
                self.assertNotIn('U1', labels(s))
                self.assertNotIn('U5', labels(s))

    def test_duplicate_article_trial_and_followup_with_separate_registration(self):
        for case in ('same_paper', 'same_doi', 'same_pmc', 'registered_twice', 'extension'):
            with self.subTest(case=case):
                s = fixture()
                ids = ('U1', 'U2', 'U3')
                if case == 'same_paper':
                    ids = ('U1', 'U5', 'U3')
                elif case in ('same_doi', 'same_pmc'):
                    field = 'doi' if case == 'same_doi' else 'pmcid'
                    s.docs['1'][field] = s.docs['2'][field] = 'same'
                elif case == 'registered_twice':
                    s.events[1]['registrations'] = {'NCT00000001': ['2#a2']}
                    s.spans['2#a2']['text'] = 'NCT00000001'
                else:
                    s.events[1]['name'] = s.events[0]['name']
                calls, log, _ = self.exercise(s, [synthesis(s, ids)])
                self.assertEqual(list(calls), ['write'])
                self.assertEqual(log['reason'], 'binding_failure')

    def test_reject_wrong_card_context_bare_wide_uses_or_mixed_schema(self):
        s = fixture()
        good = synthesis(s)
        context = next(x for x, sid in full_writer.project(s)[1].items() if sid == '3#a1')
        for bad in (dict(good, witnesses=good['witnesses'][:2]),
                    dict(good, witnesses=['U3:' + context] + good['witnesses'][1:]),
                    dict(good, witnesses=['U3:' + labels(s)['U2'].split(':')[1]] + good['witnesses'][1:]),
                    dict(good, witnesses=[labels(s)['U1']] * 3),
                    dict(good, outcome='  '), dict(good, uses=['U1']), dict(uses=['U1', 'U2', 'U3'], text=SUMMARY)):
            with self.subTest(case=bad):
                clone = deepcopy(s)
                calls, log, _ = self.exercise(clone, [bad])
                self.assertEqual(list(calls), ['write'])
                self.assertTrue(log['fallback'])
                self.assertEqual(clone.answer, s.answer)

    def test_modes_do_not_mix(self):
        for opt in (dict(inline=True), dict(inline_card_evidence=True), dict(outcome_map='map'),
                    dict(outcome_map='direct'), dict(evidence_rebind=True), dict(evidence_menu=True),
                    dict(order='text_first'), dict(revision='complete_comparisons'), dict(reminder=True)):
            calls, log, _ = self.exercise(fixture(), [], options=opt)
            self.assertEqual((calls, log['reason']), ({}, 'relation_requires_plain_p1'))
        self.assertEqual(self.exercise(fixture(), [], shared=(b'x', b'y'))[0], {})

    def test_default_cannot_use_new_syntax(self):
        s = fixture()
        calls, log, _ = self.exercise(s, [synthesis(s)], options={'relation_witnesses': False})
        self.assertEqual(list(calls), ['write'])
        self.assertNotIn('relation_witnesses', log)
        self.assertTrue(log['fallback'])

    def test_misleading_ordinary_card_is_not_auto_expanded(self):
        bad = dict(text=OVERREACH, uses=['U5'])
        other = dict(text='Relapse fell in Pine.', uses=['U2'])
        calls, log, _ = self.exercise(fixture(), [bad, other], drop=[1])
        self.assertEqual(len(user(calls['local'])['cases'][-1]['excerpts']), 1)
        self.assertEqual([r['index'] for r in user(calls['whole'])['answer']], [2])
        self.assertEqual(log['final_indices'], [2])
        # An undetected overclaim can still survive two mistaken passes.
        _, log, row = self.exercise(fixture(), [bad, other])
        self.assertFalse(log['fallback'])
        self.assertEqual(row['sentences'][0]['sentence1'], dict(text=OVERREACH, supported_citations=['1']))

    def test_registered_but_discordant_or_other_outcome_requires_semantic_check(self):
        for case in ('opposite', 'other_endpoint', 'unlinked_extension'):
            s = fixture()
            if case == 'other_endpoint':
                s.spans['3#a0']['text'] = 'Admissions fell in Moss.'
            if case == 'unlinked_extension':
                s.spans['3#a0']['text'] = 'Moss was the longer follow-up of Oak.'
            s.docs['3']['abstract'] = s.spans['3#a0']['text'] + ' ' + s.spans['3#a1']['text']
            false = synthesis(s, text=OVERREACH)
            calls, log, _ = self.exercise(deepcopy(s), [false], drop=[1])
            self.assertEqual(list(calls), ['write', 'complete', 'local'])
            self.assertTrue(log['fallback'])
            _, log, row = self.exercise(s, [false])
            self.assertFalse(log['fallback'])
            self.assertEqual(len(row['references']), 3)

    def test_whole_remove_unsafe_and_truncation(self):
        for options in [dict(reject=[1]), dict(unsafe=True)] + [
                dict(limited=tag) for tag in ('write', 'complete', 'local', 'whole')]:
            s = fixture()
            before = export.render(s, 'fixture', 'replay')
            calls, log, row = self.exercise(s, [synthesis(s)], **options)
            self.assertLessEqual(len(calls), 4)
            self.assertTrue(log['fallback'])
            self.assertEqual(row, before)

    def test_missing_registry_and_repeated_followup_only_block_wide_branch(self):
        for case in ('missing', 'multi', 'second_registration', 'outside'):
            s = fixture()
            s.answer.pop(3)  # only three papers remain
            if case == 'missing':
                s.events[0]['registrations'] = {}
            elif case == 'multi':
                s.events[0]['registrations']['NCT11111111'] = ['1#a2']
                s.spans['1#a2']['text'] += ' NCT11111111'
            elif case == 'second_registration':
                s.events[1]['name'] = s.events[0]['name']
            else:
                s.events[0]['sources'].remove('1#a2')
            atom = [dict(uses=['U1'], text='Relapse fell in Oak.')]
            off = self.exercise(deepcopy(s), atom, options={'relation_witnesses': False})
            on = self.exercise(s, atom)
            self.assertFalse(on[1]['relation_witnesses']['enabled'])
            self.assertEqual((off[0], off[2]), (on[0], on[2]))

    def test_no_implicit_coverage_from_registration_or_unrelated_card(self):
        s = fixture()
        s.answer.append(dict(text='A hidden comparison.', spans=['1#a0', '3#a0']))
        s.spans['3#a2']['text'] += ' There were 945 participants.'
        s.docs['3']['abstract'] += ' There were 945 participants.'
        bad = synthesis(s, text='In 945 participants across studies, relapse varied.')
        atom = dict(uses=['U2'], text='Relapse fell in Pine.')
        calls, log, row = self.exercise(s, [bad, atom])
        self.assertEqual(log['excluded_positions'], [6])
        self.assertEqual(log['flags'], [['unlocated_number'], []])
        self.assertTrue(all(b'945' not in calls[tag] for tag in ('write', 'local', 'whole')))
        self.assertEqual(log['final_indices'], [2])
        self.assertEqual(len(row['references']), 1)

    def test_whole_can_remove_relation_only(self):
        s = fixture()
        atom = dict(uses=['U1'], text='Relapse fell in Oak.')
        calls, log, row = self.exercise(s, [synthesis(s), atom], reject=[1])
        self.assertEqual(len(user(calls['whole'])['answer']), 2)
        self.assertEqual(log['kept'], [1, 2])
        self.assertEqual(log['final_indices'], [2])
        self.assertEqual([r['record_id'] for r in row['references']], ['PMID: 1'])
        self.assertEqual(row['sentences'][0]['sentence1']['text'], atom['text'])
