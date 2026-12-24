"""Inventory fixtures only. Stub replies exercise data flow, never reviewer ability."""
import json
import unittest
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

from jsonschema import Draft202012Validator

from docs.full_comparison.bound import ceiling
from medharness import _writer_contract as p, comparison_completion as cc, export
from medharness import full_writer as fw, relation_witnesses as rw
from medharness.pipeline import State

CFG = dict(enabled=True, order='uses_first', revision='preserve_explicit',
           comparison_fidelity=True, relation_completion=True, outcome_map='off')
SIDES = [('Atlas', '2030', 'northern', 5, 9, 'significant'),
         ('Birch', '2031', 'southern', 6, 8, 'not significant')]
JOINT = ('For week-one damage with sleeves versus boxes, Atlas at the northern depot and '
         'Birch at the southern depot both reported lower rates, significant only in Atlas.')


def local_rows(cases, denied=()):
    return dict(sentences=[dict(index=c['index'], supported=c['index'] not in denied, defect='')
                           for c in cases])


def warehouse(*, named=False, extra='', retain_extra=False, deny=(), residual=True,
              no_context=False, population=None, permutation=(1, 2, 1, 2)):
    state = State('warehouse', 'Compare week-one damage by depot, including uncertainty.')
    draft, completed, packets = [], [], {}
    for k, (name, year, place, a, b, sig) in enumerate(SIDES, 1):
        result = (f'{name} measured week-one damage of {a}% with sleeves versus {b}% with '
                  f'boxes, a reduction that was {sig}. Returns increased for rush shipments.')
        label = f'{name} covers all shipments at the {place} depot.'
        if k == 1 and population:
            label = population
        register = f'Stock code DEPOT-{k}.'
        key = str(k)
        ids = [key + '#' + i for i in ('r', 'c', 'i')]
        state.docs[key] = dict(key=key, pmid=key, title=name, year=year,
                               abstract=' '.join([result, label, register]))
        for sid, text in zip(ids, [result, label, register]):
            state.spans[sid] = dict(id=sid, key=key, view='abstract', section='', text=text)
        state.log('study_map', 0, key=key, sources=ids, findings=[dict(result=ids[:1])],
                  edges=dict(identity=ids[1:]), registrations={f'DEPOT-{k}': ids[2:]})
        location = f' at the {place} depot'
        qualifier = ' for bulk crates' if k == 1 and population else ''
        tail = f'{name}{qualifier}{location} reported less week-one damage with sleeves than with boxes.'
        state.answer.append(dict(text=tail, spans=ids[:2]))
        state.evidence.extend(ids[:2])
        draft.append(f'{name} ({year}){location if named else ""} reported {a}% week-one '
                     f'damage with sleeves versus {b}% with boxes, a decrease that was {sig}.')
        completed.append(draft[-1])
    if no_context:
        for row in list(state.answer):
            state.answer.append(dict(text=row['text'], spans=row['spans'][:1]))
    for i, row in enumerate(state.answer[:2]):
        extra_fact = extra if i == 0 else ''
        draft.append(row['text'][:-1] + extra_fact + '.')
        completed.append(completed[i] if named else completed[i].replace(
            ') reported', f') at the {SIDES[i][2]} depot reported'))
    if population or retain_extra:
        completed[2] = draft[2]
    slots = [1, 2, 3, 4] if no_context else permutation
    packet = dict(sentences=[dict(uses=[f'U{unit}'], text=text)
                             for unit, text in zip(slots, draft, strict=True)])

    def backend(tag, raw):
        wire = json.loads(raw)
        packets[tag] = wire
        data = json.loads(wire['messages'][1]['content'])
        if tag == 'write':
            value = packet
        elif tag == 'complete':
            value = {f'sentence{i}': text for i, text in enumerate(completed, 1)}
        elif tag == 'local':
            value = local_rows(data['cases'], deny)
        elif tag == 'whole':
            value = dict(reject=[], residual_safe=residual, defect='')
        else:
            raise AssertionError(tag)
        return dict(finish='stop', value=value, prompt=1, completion=1)

    fw.deliver(SimpleNamespace(cfg={'full_writer': CFG}), state, backend=backend)
    return state, packets


def mock_edit(state, summary):
    """Simulate the specified suffix projection on fixtures only. No change to the baseline."""
    pairs = ceiling(state)['pairs']
    assert pairs
    prefix = state.answer[:pairs[0][1] - 1]
    links = [sid for anchor, _ in pairs for sid in prefix[anchor-1]['spans']]
    return replace(state, answer=prefix + [dict(text=summary, spans=links)])


def admission(state, candidate, *, denied=(), rejected=(), safe=True, missing=False):
    """Deliberately fallible replies for the unchanged admission code."""
    event = state.events[-1]
    inputs, aliases, _ = fw.project(replace(state, answer=event['original']))
    inverse = {sid: label for label, sid in aliases.items()}
    rows = [dict(text=a['text'], source_ids=[inverse[s] for s in a['spans']])
            for a in candidate.answer]
    seen = {}

    def ask(tag, system, data, schema):
        seen[tag] = data
        if tag == 'local':
            return local_rows(data['cases'][1:] if missing else data['cases'], denied)
        return dict(reject=list(rejected), residual_safe=safe, defect='')

    result = p.admit(inputs['sources'], rows, state.question, ask)
    return result, seen


def all_rows(checks, n):
    return (checks['status'] == 'global_checked' and checks['flags'] == [[] for _ in range(n)]
            and checks['kept'] == checks['final_indices'] == list(range(1, n+1)))


class Bound(unittest.TestCase):
    def test_ordinary_cannot_merge_even_with_registration_options(self):
        s, packets = warehouse()
        self.assertEqual(list(packets), ['write', 'complete', 'local', 'whole'])
        log = s.events[-1]
        original = replace(s, answer=log['original'])
        payload, aliases, _ = fw.project(original)
        self.assertEqual(len(rw.index(s, payload, aliases)[0]), 2)
        self.assertEqual(log['relation_completion'], dict(status='off_path', plan=None))
        schema = packets['complete']['response_format']['json_schema']['schema']
        short = dict(sentence1='A.', sentence2='B.', sentence3=JOINT)
        self.assertFalse(Draft202012Validator(schema).is_valid(short))
        with self.assertRaises(ValueError):
            cc.apply([{}] * 4, short)
        self.assertEqual([x['spans'] for x in log['first_draft']], [x['spans'] for x in s.answer])

    def test_same_paths_cannot_distinguish_removal_identity_or_unique_exception(self):
        # The inventory label belongs to the entire report. The last variant instead
        # introduces a distinct endpoint/subgroup, even when Complete omitted it.
        cases = [warehouse(named=True), warehouse(),
                 warehouse(extra=', but returns increased for rush shipments'),
                 warehouse(extra=', but returns increased for rush shipments', retain_extra=True)]
        for state, _ in cases:
            before = deepcopy(state)
            self.assertEqual(ceiling(state), dict(status='structural_only', pairs=[[1, 3], [2, 4]]))
            self.assertEqual(state, before)
        self.assertEqual(cases[1][0].answer, cases[2][0].answer)
        self.assertNotEqual(cases[1][0].events[-1]['first_draft'],
                            cases[2][0].events[-1]['first_draft'])

    def test_no_inheritance_from_filtered_answer_or_unsafe_delivery(self):
        self.assertEqual(ceiling(warehouse(deny=[3])[0])['status'], 'filtered_or_incomplete')
        self.assertEqual(ceiling(warehouse(residual=False)[0])['pairs'], [])
        self.assertEqual(ceiling(warehouse(permutation=(1, 2, 1, 1))[0])['pairs'], [])

    def test_reverse_and_partial_paths_do_not_make_an_ordered_repeat(self):
        from docs.full_comparison.bound import _contained
        self.assertTrue(_contained(['r', 't'], ['r', 'c', 't']))
        self.assertFalse(_contained(['r', 't'], ['t', 'c', 'r']))
        self.assertFalse(_contained(['r', 'other'], ['r', 'c', 't']))

    def test_provenance(self):
        s, _ = warehouse()
        s.events[-1]['first_draft'][2]['spans'].reverse()
        self.assertEqual(ceiling(s)['status'], 'binding_drift')
        s, _ = warehouse()
        s.events[-1]['aliases'].clear()
        self.assertEqual(ceiling(s)['status'], 'projection_drift')
        s, _ = warehouse()
        s.evidence.pop()
        self.assertEqual(ceiling(s)['status'], 'unverifiable_source')

    def test_whole_population_identity_vs_subset_with_same_addresses(self):
        # Exactly the same wording is safe only when the population is the analysis
        # itself. The subgroup has its own result in the second version.
        whole = warehouse(population='Atlas covers only bulk crates at the northern depot.')[0]
        subset = warehouse(population='Atlas covers all crates at the northern depot. '
                            'In the bulk subset too, week-one damage was lower with sleeves '
                            'than boxes. No significance test was reported for this subset.')[0]
        proposed = JOINT.replace('Atlas at', 'Atlas for bulk crates at')
        for state in [whole, subset]:
            self.assertEqual(ceiling(state)['status'], 'structural_only')
            check, _ = admission(state, mock_edit(state, proposed))
            self.assertTrue(all_rows(check, 3))
        self.assertEqual(whole.answer, subset.answer)
        self.assertNotEqual(whole.spans, subset.spans)

    def test_unavailable_identity_can_pass_structure(self):
        # Shorter late paths omit the label. A later sentence claiming it anyway
        # must not authorize deletion or get support from another position.
        s, _ = warehouse(no_context=True)
        self.assertEqual(ceiling(s)['status'], 'structural_only')
        self.assertNotIn('1#c', s.answer[2]['spans'])

    def test_real_render_exact_prefix_and_bibliography(self):
        s, _ = warehouse()
        edited = mock_edit(s, JOINT)
        old, new = [export.render(x, 'toy', 'toy') for x in [s, edited]]
        self.assertEqual(old['sentences'][:2], new['sentences'][:2])
        self.assertEqual(old['references'], new['references'])
        self.assertEqual(old['response_str'].split('\nReferences\n')[1],
                         new['response_str'].split('\nReferences\n')[1])
        self.assertEqual(new['sentences'][2]['sentence3']['supported_citations'], ['1', '2'])
        self.assertEqual(edited.evidence, s.evidence)
        self.assertFalse(export.verbatim_issues(edited))
        checks, seen = admission(s, edited)
        self.assertTrue(all_rows(checks, 3))
        self.assertEqual(seen['local']['cases'][::-1], seen['whole']['answer'])
        self.assertEqual(len(seen['whole']['answer'][-1]['excerpts']), 4)

    def test_safe_residual_does_not_preserve_core(self):
        s, _ = warehouse()
        edit = mock_edit(s, JOINT)
        for failure in [dict(denied=[1]), dict(rejected=[2]), dict(rejected=[3]),
                        dict(safe=False), dict(missing=True)]:
            checks, _ = admission(s, edit, **failure)
            self.assertFalse(all_rows(checks, 3))
            if 'rejected' in failure or 'denied' in failure:
                self.assertEqual(checks['status'], 'global_checked')
        checks, _ = admission(s, mock_edit(s, 'Damage fell by 88%.'))
        self.assertIn('unlocated_number', checks['flags'][-1])
        self.assertFalse(all_rows(checks, 3))

    def test_misattribution_and_inference_survive_unreliable_reviewers(self):
        s, _ = warehouse()
        for bad in [JOINT.replace('northern', 'X').replace('southern', 'northern').replace('X', 'southern'),
                    'Both reports found equally large reductions.',
                    'Only Atlas reached significance, proving an interaction with depot.',
                    'Damage decreased significantly in both depots.',
                    'Damage decreased in both depots.']:
            edit = mock_edit(s, bad)
            checks, _ = admission(s, edit)
            self.assertTrue(all_rows(checks, 3))
            self.assertEqual(export.render(s, 'toy', 'toy')['references'],
                             export.render(edit, 'toy', 'toy')['references'])


if __name__ == '__main__':
    unittest.main()
