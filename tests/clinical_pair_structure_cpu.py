"""Standalone. Run python3 -ISB tests/clinical_pair_structure_cpu.py. No file inputs."""
import sys


def isolate(event, args):
    if (event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.fork', 'os.posix_spawn', 'os.spawn',
                          'os.system', 'pty.', 'ctypes.', 'os.startfile', 'os.kill'))
            or event == 'import' and args[0].split('.')[0] in {'torch', 'cupy', 'cuda', 'jax', 'tantivy'}):
        raise SystemExit('forbidden operation ' + event)
    if event == 'open':
        name, mode, flags = args
        if flags & 3 or str(name).startswith(('/dev/nvidia', '/dev/kfd', '/dev/dri')):
            raise SystemExit('forbidden open')
        if 'medharness/' in str(name) and not str(name).endswith('.py'):
            raise FileNotFoundError('read source only')


if (__name__ != '__main__' or not sys.flags.isolated or not sys.flags.no_site
        or not sys.dont_write_bytecode or not __debug__):
    raise RuntimeError('standalone python3 -ISB required')
sys.addaudithook(isolate)

import os
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

if (os.environ.get('CUDA_VISIBLE_DEVICES') != '' or os.environ.get('GIT_ALLOW_PROTOCOL') != ''
        or os.environ.get('GIT_NO_LAZY_FETCH') != '1' or os.environ.get('GIT_OPTIONAL_LOCKS') != '0'):
    raise RuntimeError('set the offline environment first')


# -IS excludes installed packages. Validate the exact keyword subset used by these
# fixtures, rejecting unknown keywords. Production deliver still uses jsonschema.
class FixtureValidator:
    def __init__(self, schema):
        self.schema = schema

    def is_valid(self, x):
        s = self.schema
        if set(s) == {'anyOf'}:
            return any(FixtureValidator(branch).is_valid(x) for branch in s['anyOf'])
        kind = s['type']
        assert set(s) <= {'type', 'enum', 'items', 'minItems', 'maxItems', 'minLength',
                          'properties', 'required', 'additionalProperties'}, s
        if type(x) is not {'object': dict, 'array': list, 'string': str, 'integer': int, 'boolean': bool}[kind]:
            return False
        if 'enum' in s and x not in s['enum']:
            return False
        if kind == 'object':
            fields = s['properties']
            return (set(s['required']) <= x.keys() and (s.get('additionalProperties', True) or x.keys() <= fields.keys())
                    and all(FixtureValidator(fields[k]).is_valid(v) for k, v in x.items() if k in fields))
        if kind == 'array':
            return (s.get('minItems', 0) <= len(x) <= s.get('maxItems', len(x))
                    and all(FixtureValidator(s['items']).is_valid(v) for v in x))
        return kind != 'string' or len(x) >= s.get('minLength', 0)


validator = ModuleType('jsonschema')
validator.Draft202012Validator = FixtureValidator
sys.modules['jsonschema'] = validator
index = ModuleType('medharness.index')
index.terms = str.split  # import-time stopword tables only
sys.modules[index.__name__] = index
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medharness import _writer_contract as p, export, full_writer as writer, pair_guide
from medharness import pair_structure as slot, scope_synthesis as scope
from medharness.pipeline import State, Harness


P1 = dict(enabled=True, order='uses_first', revision='preserve_explicit',
          relation_completion=True, outcome_map='off')
ON = dict(P1, pair_structure=True)
A, B = '99000000001', '99000000002'
PASSAGE = 'PMC' + B + ':p0'
FIRST = 'At Alder in cold bays on shift 2, scanner and manual sorting missed 12 and 18 parcels respectively.'
SECOND = 'At Birch in dry bays on shift 5, scanner and manual sorting missed 16 and 17 parcels respectively.'
OTHER = 'At Alder in cold bays on shift 2, scanner and manual sorting damaged 3 and 4 parcels respectively.'
IDENTITY = 'The cold bay sorting run on shift 2 took place at Alder.'
UPSTREAM = 'The warehouse logs describe missed parcels under different storage conditions.'
LINK = ('Scanner sorting missed fewer parcels than manual sorting in Alder cold bays on shift 2, '
        'while the comparison was inconclusive in Birch dry bays on shift 5.')
PRIVATE = 'unprojected-note'
PAIR = ['U3', 'U2']


def event(state, stage):
    item, = [e for e in state.events if e['stage'] == stage]
    return item


def warehouse(*, reverse=False, separate=False, crowded=False, challenged_fill=False, contrast=('C1', 'C2')):
    s = State('invented', 'Compare missed parcels for scanner versus manual sorting at Alder and Birch.')
    first = FIRST if not separate else FIRST.replace('At Alder in', 'In')
    result = first[:-1] + ', a significant difference, with 3 and 4 parcels damaged respectively.'
    s.docs = {
        A: dict(key=A, pmid=A, pmcid='PMC' + A, title='Sorting log', year=2020, doi='10.fiction/a',
                abstract=IDENTITY + '\n' + result + '\n' + PRIVATE + '.'),
        B: dict(key=B, pmid=B, pmcid='PMC' + B, title='Sorting ledger', year=2021, doi='10.fiction/b',
                abstract='The dry bay sorting run on shift 5 took place at Birch.',
                passages={PASSAGE: dict(section='Log', text=SECOND[:-1] + ', an inconclusive comparison.')}),
    }
    if crowded:
        s.docs[A]['abstract'] += '\n' + OTHER
    for doc in s.docs.values():
        s.spans.update({sp['id']: sp for sp in Harness.spans_of(None, doc)})
    left = [A + '#a1'] if separate else [A + '#a1', A + '#a0']
    right = [PASSAGE + '.s0', B + '#a0']
    pool = dict(C1=dict(text=first, spans=left), C2=dict(text=SECOND, spans=right),
                C3=dict(text=OTHER if not separate else OTHER.replace('At Alder in', 'In'), spans=list(left)))
    if crowded:
        pool['C3']['spans'] = [A + '#a3']
    order = ['C1', 'C2', 'C3'] if reverse else ['C3', 'C2', 'C1']
    if separate:
        pool['C4'] = dict(text=IDENTITY, spans=[A + '#a0'])
        order.append('C4')
    facets = [dict(part='Parcel log ' + cid, ids=[cid]) for cid in order]
    s.events.extend([dict(stage='scope_review', response=dict(facets=facets), error=None),
                     dict(stage='scope_pool', candidates=pool, eligible=list(pool), facets=facets)])
    replies = [dict(ids=order), dict(violations=[])]
    if challenged_fill:
        replies = [dict(ids=['C2', 'C1']), dict(violations=[dict(id='C3', reason='objection')]),
                   dict(violations=[])]
    replies += [dict(left=contrast[0], right=contrast[1], kind='scope', text=UPSTREAM),
                dict(supported=True, reason='private-verdict')]

    def scripted(model, system, data, schema, limit):
        value = replies.pop(0)
        assert FixtureValidator(schema).is_valid(value)
        return value, dict(finish='stop'), None

    h = SimpleNamespace(llm=object(), cfg=dict(focus=dict(max_sentences=8), verifier={},
                                              scope_synthesis=dict(guard_challenged_fills=True)))
    with patch.object(scope, 'LLM', return_value=object()), patch.object(scope.study_binding, 'ask', scripted):
        scope.finish(h, s, (pool, {}, facets), 'G')
    assert not replies and s.answer[-1]['text'] == UPSTREAM
    return State(**s.to_json())


def independent(left='U3', *, crowded=False, identity=False):
    first = dict(uses=[left], text=FIRST)
    if crowded:
        first = dict(uses=[left, 'U1'], text=FIRST[:-1] + ' and damaged 3 and 4 parcels respectively.')
    if identity:
        first = dict(uses=[left, 'U4'], text=FIRST)
    return [first, dict(uses=['U2'], text=SECOND)]


def proposal(link=LINK, pair=PAIR, rows=None):
    choice = dict(decision='skip') if link is None else dict(decision='describe', uses=list(pair), text=link)
    return dict(relation=choice, sentences=independent() if rows is None else rows)


def body(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


def deliver(before, reply, options=ON, *, local_no=(), whole_no=(), safe=True, edit=None,
            local_missing=False, finish='stop', shared=None, verify=True):
    state = deepcopy(before)
    original = deepcopy((before, reply, options))
    calls = []

    def backend(tag, raw):
        calls.append((tag, raw))
        data = body(raw)
        if tag == 'write':
            value = reply
        elif tag == 'complete':
            if 'positions' in data:
                value = {r['position']: r['draft'] for r in data['positions']}
                if edit:
                    value.update(edit)
            else:
                value = dict(decision='keep', witnesses=[])
        elif tag == 'local':
            votes = [dict(index=r['index'], supported=r['index'] not in local_no,
                          defect='unsupported' if r['index'] in local_no else '') for r in data['cases']]
            value = dict(sentences=votes[1:] if local_missing else votes)
        elif tag == 'whole':
            value = dict(reject=list(whole_no), residual_safe=safe, defect='context' if whole_no else '')
        else:
            raise AssertionError(tag)
        return dict(value=value, finish=finish if tag == 'write' else 'stop', prompt=120, completion=45)

    with patch.object(writer, '_local', side_effect=AssertionError('no transport')):
        writer.deliver(SimpleNamespace(cfg=dict(full_writer=options)), state, backend=backend, shared_write=shared)
    row = export.render(state, 'warehouse', 'offline')
    assert (before, reply, options) == original
    assert state.events[:len(before.events)] == before.events
    assert export.verbatim_issues(state) == []
    audit = None
    if verify:
        audit = slot.verify_delivery(before.to_json(), state.to_json(), structured=options.get('pair_structure') is True,
                                     include_bytes=True)
        assert list(audit.pop('requests').items()) == calls
    return SimpleNamespace(calls=calls, state=state, log=state.events[-1], row=row, audit=audit)


class StructureTest(unittest.TestCase):
    def compare(self, s, structured, flat, **votes):
        test = deliver(s, structured, **votes)
        control = deliver(s, dict(sentences=flat), P1, **votes)
        self.assertNotEqual(test.calls[0], control.calls[0])
        self.assertEqual(test.calls[1:], control.calls[1:])
        self.assertEqual(test.row, control.row)
        for key in ('uses', 'first_draft', 'candidate', 'flags', 'kept', 'status', 'final_indices',
                    'relation_completion', 'admitted', 'fallback', 'reason'):
            self.assertEqual(test.log[key], control.log[key], key)
        return test

    def test_w1_only_changes_format_and_candidate_addresses(self):
        for reverse, contrast, pair in [(False, ('C1', 'C2'), PAIR), (True, ('C1', 'C2'), ['U1', 'U2']),
                                        (False, ('C2', 'C1'), ['U2', 'U3'])]:
            with self.subTest(pair=pair):
                s = warehouse(reverse=reverse, contrast=contrast)
                before = s.to_json()
                check = slot.reconstruct(s, include_bytes=True)
                self.assertEqual(check, slot.reconstruct(before, include_bytes=True))
                self.assertEqual(s.to_json(), before)
                self.assertEqual(check['pair'], pair)
                self.assertEqual(check['pair'], pair_guide.reconstruct(s)['pair'])
                self.assertEqual(check['original_w1_sha256'], pair_guide.reconstruct(s)['original_w1_sha256'])
                self.assertTrue(check['eligible'])
                x, y = (json.loads(check[k]) for k in ('original_w1', 'structured_w1'))
                self.assertEqual(y['messages'][1], x['messages'][1])
                self.assertEqual(body(check['structured_w1']), writer.project(s)[0])
                self.assertEqual(y['messages'][0]['content'].split('Return a JSON')[0],
                                 p.WRITE.partition('Return only a JSON')[0])
                for marker in (UPSTREAM, 'private-verdict', PRIVATE, '"C1"', 'contrast_check', 'scope_merge'):
                    self.assertNotIn(marker, check['structured_w1'].decode())
                forms = y['response_format']['json_schema']['schema']['properties']
                self.assertEqual(list(forms), ['relation', 'sentences'])
                skip, use = forms['relation']['anyOf']
                self.assertEqual(skip['required'], ['decision'])
                self.assertEqual(use['required'], ['decision', 'uses', 'text'])
                self.assertEqual(use['properties']['uses']['items']['enum'], pair)
                y['messages'][0] = x['messages'][0]
                y['response_format']['json_schema']['schema'] = x['response_format']['json_schema']['schema']
                self.assertEqual(x, y)
                rows = independent('U1' if reverse else 'U3')
                run = self.compare(s, proposal(pair=pair, rows=rows), [dict(uses=pair, text=LINK), *rows])
                self.assertEqual(run.calls[0][1], check['structured_w1'])
                self.assertEqual(run.audit['selected'], pair)
                self.assertEqual(run.log['uses'][0], pair)
                self.assertEqual(run.state.answer[0]['spans'], s.answer[-1]['spans'])

    def test_joint_delivery_and_exact_export(self):
        s = warehouse()
        rows = independent()
        rows[1]['uses'].append('U2')
        test = self.compare(s, proposal(rows=rows), [dict(uses=PAIR, text=LINK), *rows])
        self.assertEqual([k for k, _ in test.calls], ['write', 'complete', 'local', 'whole'])
        self.assertEqual(test.log['collapsed_uses_positions'], [3])
        self.assertEqual(test.audit['uses'], [PAIR, ['U3'], ['U2']])
        self.assertEqual(test.audit['decision'], 'describe')
        self.assertEqual(test.audit['delivered_position'], 1)
        self.assertEqual(test.log['first_draft'], test.log['candidate'])
        self.assertEqual([r['text'] for r in test.state.answer], [LINK, FIRST, SECOND])
        local, whole = [body(raw) for _, raw in test.calls[2:]]
        self.assertEqual(local['cases'][::-1], whole['answer'])
        for row, case in zip(test.state.answer, whole['answer'], strict=True):
            self.assertEqual({test.log['aliases'][k]: v['text'] for k, v in case['excerpts'].items()},
                             {sid: s.spans[sid]['text'] for sid in row['spans']})
        self.assertEqual([next(iter(x.values()))['supported_citations'] for x in test.row['sentences']],
                         [['1', '2'], ['1'], ['2']])
        self.assertEqual([r['ref_excerpt'] for r in test.row['references']],
                         [' ... '.join(s.spans[sid]['text'] for sid in s.answer[i]['spans']) for i in (2, 1)])
        self.assertIn(LINK[:-1] + ' [1, 2].', test.row['response_str'])
        self.assertNotIn(UPSTREAM[:-1], test.row['response_str'])
        self.assertNotIn(PRIVATE, test.row['response_str'])

    def test_occupied_ordinary_slots_and_skip(self):
        s = warehouse(crowded=True)
        rows = independent(crowded=True)
        for link in [None, LINK]:
            flat = rows if not link else [dict(uses=PAIR, text=link), *rows]
            run = self.compare(s, proposal(link, rows=rows), flat)
            self.assertEqual(run.log['uses'][-2:], [['U3', 'U1'], ['U2']])
            self.assertEqual(run.state.answer[-2]['spans'], s.answer[2]['spans'] + s.answer[0]['spans'])
            if link:
                self.assertNotIn(A + '#a3', run.state.answer[0]['spans'])
            self.assertEqual(run.audit['selected'], PAIR if link else [])
            self.assertEqual(run.audit['delivered_position'], 1 if link else None)
            self.assertEqual(run.audit['decision'], 'describe' if link else 'skip')
            self.assertEqual([r['text'] for r in run.state.answer], [r['text'] for r in flat])
            self.assertNotIn(UPSTREAM[:-1], run.row['response_str'])

    def test_separate_scripted_choices_move_only_the_new_binding(self):
        s = warehouse(crowded=True)
        rows = independent(crowded=True)
        plain = deliver(s, dict(sentences=rows), P1)
        chosen = deliver(s, proposal(rows=rows))
        self.assertEqual(plain.audit['pair'], chosen.audit['pair'])
        self.assertEqual(plain.audit['pair_positions'], [])
        self.assertEqual(chosen.audit['delivered_pair_positions'], [1])
        self.assertEqual(plain.audit['uses'], chosen.audit['uses'][1:])
        self.assertEqual(plain.state.answer, chosen.state.answer[1:])
        self.assertEqual(plain.log['candidate'], chosen.log['candidate'][1:])
        self.assertEqual(plain.log['attempts'], chosen.log['attempts'])
        self.assertEqual(plain.log['attempts'], 4)
        self.assertTrue(all(left != right for left, right in zip(plain.calls, chosen.calls, strict=True)))

    def test_actual_pair_use_in_control_and_shared_path_lookalike(self):
        s = warehouse()
        flat = [dict(uses=PAIR[::-1], text=LINK), *independent()]
        control = deliver(s, dict(sentences=flat), P1)
        self.assertEqual(control.audit['offered'], [])
        self.assertEqual(control.audit['pair_positions'], [1])
        self.assertEqual(control.audit['delivered_pair_positions'], [1])
        flat[0]['uses'] = ['U1', 'U2']
        run = self.compare(s, proposal(None, rows=flat), flat, local_no=[1])
        self.assertEqual(run.log['first_draft'][0]['spans'], s.answer[-1]['spans'])
        self.assertEqual(run.audit['uses'][0], ['U1', 'U2'])
        self.assertEqual(run.audit['pair_positions'], [])
        self.assertEqual(run.audit['delivered_pair_positions'], [])
        self.assertEqual(run.audit['selected'], [])
        self.assertEqual(run.state.answer, [s.answer[2], s.answer[1]])

    def test_missing_identity_never_migrates_between_positions(self):
        s = warehouse(separate=True)
        rows = independent(identity=True)
        skip = self.compare(s, proposal(None, rows=rows), rows)
        self.assertEqual(skip.audit['selected'], [])
        self.assertEqual(skip.state.answer[0]['spans'], [A + '#a1', A + '#a0'])
        self.assertEqual(skip.state.answer[1]['text'], SECOND)
        refused = self.compare(s, proposal(rows=rows), [dict(uses=PAIR, text=LINK), *rows], local_no=[1])
        candidate = refused.log['candidate'][0]
        self.assertNotIn(A + '#a0', candidate['spans'])
        cases = body(refused.calls[2][1])['cases'][::-1]
        self.assertFalse(any('Alder' in x['text'] for x in cases[0]['excerpts'].values()))
        self.assertIn(IDENTITY, [x['text'] for x in cases[1]['excerpts'].values()])
        self.assertEqual(refused.audit['selected'], PAIR)
        self.assertIsNone(refused.audit['delivered_position'])
        self.assertEqual(refused.row, skip.row)

    def test_static_local_whole_and_completion_veto(self):
        s = warehouse()
        rows = independent()
        bad = ['Only Alder recorded fewer missed parcels.',
               'Alder missed fewer parcels while Birch damaged fewer parcels.',
               'The significant result at Alder and nonsignificant result at Birch prove opposite effects.',
               'The warehouses establish an interaction with storage conditions.',
               'The bays explain the mechanism and establish heterogeneity.']
        for link, votes, stage in [
            ('The two warehouses missed 803 parcels.', {}, 'static'),
            (LINK, dict(edit={'sentence1': 'The two warehouses missed 803 parcels.'}), 'static'),
            *[(text, dict(local_no=[1]), 'local') for text in bad],
            (LINK, dict(edit={'sentence1': bad[-1]}, whole_no=[1]), 'whole'),
            (LINK, dict(whole_no=[1]), 'whole'),
        ]:
            with self.subTest(stage=stage, link=link):
                test = self.compare(s, proposal(link), [dict(uses=PAIR, text=link), *rows], **votes)
                self.assertEqual(test.audit['candidate_position'], 1)
                self.assertIsNone(test.audit['delivered_position'])
                self.assertEqual(test.log['flags'][0], ['unlocated_number'] if stage == 'static' else [])
                self.assertEqual([x['index'] for x in body(test.calls[2][1])['cases']],
                                 [3, 2] if stage == 'static' else [3, 2, 1])
                self.assertEqual([x['index'] for x in body(test.calls[3][1])['answer']],
                                 [1, 2, 3] if stage == 'whole' else [2, 3])
                self.assertEqual(test.state.answer, [s.answer[2], s.answer[1]])
                self.assertNotIn(UPSTREAM[:-1], test.row['response_str'])
        for votes, indices in [(dict(local_no=[2]), [1, 3]), (dict(whole_no=[3]), [1, 2])]:
            test = self.compare(s, proposal(), [dict(uses=PAIR, text=LINK), *rows], **votes)
            self.assertEqual(test.audit['final_indices'], indices)

    def test_fallback_is_never_a_written_relation(self):
        s = warehouse()
        for votes in (dict(safe=False, whole_no=[1]), dict(whole_no=[7]), dict(whole_no=[1, 1]),
                      dict(local_no=[1, 2, 3]), dict(local_missing=True)):
            run = self.compare(s, proposal(), [dict(uses=PAIR, text=LINK), *independent()], **votes)
            self.assertTrue(run.audit['fallback'])
            self.assertIsNone(run.audit['delivered_position'])
            self.assertEqual(run.log['reason'], 'empty_after_admission')
            self.assertEqual(run.row, export.render(s, 'warehouse', 'offline'))
            self.assertEqual(run.state.evidence, s.evidence)
            self.assertEqual(run.row['sentences'][-1]['sentence4'],
                             dict(text=UPSTREAM, supported_citations=['1', '2']))
            self.assertNotIn(LINK[:-1], run.row['response_str'])
            self.assertEqual(len(run.calls), 3 if 'local_no' in votes or 'local_missing' in votes else 4)

    def test_malformed_choice_fails_once_no_citation_repair(self):
        s = warehouse(separate=True)
        wrong = [[], ['U3'], ['U3', 'U3'], ['U2', 'U3'], ['U1', 'U2'], ['U3', 'U2', 'U4'], ['U3', 'U9']]
        for value in [
            *[proposal(pair=ids) for ids in wrong],
            proposal(link=' '), proposal(None, rows=[]), proposal(rows=independent()*5),
            dict(sentences=independent()), dict(sentences=independent(), relation=dict(decision='skip')),
            dict(proposal(), relation=dict(uses=PAIR, decision='describe', text=LINK)),
            dict(proposal(), relation=dict(decision='skip', uses=PAIR, text=LINK)),
            dict(proposal(), relation=dict(decision='describe', text=LINK)),
            dict(proposal(), relation=dict(decision='guess')),
            dict(proposal(), leaked=True),
            proposal(None, rows=[dict(uses=PAIR, text=LINK)]),
            proposal(rows=[dict(uses=PAIR[::-1], text=LINK)]),
        ]:
            with self.subTest(value=value):
                run = deliver(s, value)
                self.assertEqual([tag for tag, _ in run.calls], ['write'])
                self.assertTrue(run.audit['fallback'])
                self.assertEqual(run.audit['selected'], [])
                self.assertEqual(run.log['candidate'], [])
                self.assertEqual(run.state.answer, s.answer)
        unfinished = deliver(s, proposal(), finish='length')
        self.assertEqual(unfinished.log['reason'], 'write_failure')
        self.assertEqual(unfinished.log['attempts'], 1)
        self.assertEqual(unfinished.audit['selected'], [])

    def abstains(self, s):
        before = s.to_json()
        report = slot.reconstruct(s, include_bytes=True)
        self.assertFalse(report['eligible'])
        self.assertEqual(report['pair'], [])
        self.assertEqual(report['original_w1'], report['structured_w1'])
        value = dict(sentences=independent())
        control = deliver(s, value, P1)
        test = deliver(s, value)
        self.assertNotIn('pair_structure', test.log)
        self.assertEqual(test.calls, control.calls)
        self.assertEqual(test.row, control.row)
        self.assertEqual(test.log['reason'], control.log['reason'])
        self.assertEqual(s.to_json(), before)

    def test_same_join_provenance_and_vetoes(self):
        for change in [
            lambda s: s.events.clear(),
            lambda s: s.events.append(deepcopy(event(s, 'contrast_check'))),
            lambda s: event(s, 'scope_pool')['eligible'].remove('C1'),
            lambda s: event(s, 'scope_pool')['candidates']['C1'].update(text=OTHER),
            lambda s: event(s, 'scope_pick')['response'].update(ids=['C1', 'C2', 'C3']),
            lambda s: event(s, 'scope_revision')['response']['violations'].append(dict(id='C1', reason='veto')),
            lambda s: event(s, 'contrast')['response'].update(kind='none'),
            lambda s: event(s, 'contrast')['response'].update(left='C8'),
            lambda s: event(s, 'contrast')['response'].update(left='C2'),
            lambda s: event(s, 'contrast')['response'].update(right='C3'),
            lambda s: event(s, 'contrast_check')['response'].update(supported=False),
            lambda s: event(s, 'contrast_check')['usage'].update(finish='length'),
            lambda s: event(s, 'scope_merge').update(fallback=True),
            lambda s: event(s, 'scope_merge').update(withheld_fills=['C1']),
            lambda s: s.events.append(dict(stage='dependency_decision', index=4, removed=True)),
            lambda s: s.events.append(dict(stage='pair_split')),
            lambda s: s.events.append(dict(stage='policy_decision')),
            lambda s: s.answer[2]['spans'].reverse(),
            lambda s: s.answer[-1]['spans'].reverse(),
            lambda s: s.answer.append(deepcopy(s.answer[2])),
            lambda s: s.answer.append(deepcopy(s.answer[-1])),
            lambda s: s.evidence.remove(A + '#a1'),
            lambda s: s.docs[A].update(doi='HTTPS://doi.org/10.fiction/b'),
            lambda s: s.docs[B]['passages'][PASSAGE].update(text='Extra line.\n' + s.spans[PASSAGE + '.s0']['text']),
            lambda s: s.spans[A + '#a0'].update(section='Title'),
        ]:
            with self.subTest(line=change.__code__.co_firstlineno):
                s = warehouse()
                change(s)
                self.abstains(s)
        s = warehouse(challenged_fill=True)
        self.assertEqual(event(s, 'scope_merge')['withheld_fills'], ['C3'])
        self.assertEqual(slot.reconstruct(s)['pair'], ['U2', 'U1'])
        s = warehouse()
        for key in [A, B]:
            s.events.insert(0, dict(stage='study_map', key=key, name='Identical warehouse', registrations={}))
        self.abstains(s)

    def test_real_optional_policy_chain(self):
        from medharness import evidence_policy, pair_grounding
        s = warehouse()
        answers = [dict(left=FIRST, right=SECOND), dict(supported=True, reason='a'),
                   dict(supported=True, reason='b'),
                   dict(faithful=True, compatible=True, kind='scope', basis='scope', reason='limited')]
        with patch.object(pair_grounding, 'LLM', return_value=object()), patch.object(
                scope.study_binding, 'ask', side_effect=[(r, dict(finish='stop'), None) for r in answers]):
            evidence_policy.audit(SimpleNamespace(llm=object(), cfg=dict(verifier={})), s)
        self.assertEqual(slot.reconstruct(s)['pair'], PAIR)
        self.assertEqual(deliver(s, proposal()).audit['delivered_position'], 1)
        for change in [
            lambda t: t.events.pop(),
            lambda t: event(t, 'policy_audit').update(removed=True),
            lambda t: event(t, 'policy_audit')['sides'].reverse(),
            lambda t: t.events[-3]['response'].update(supported=False),
            lambda t: event(t, 'pair_relation')['response'].update(basis='significance_only'),
            lambda t: event(t, 'pair_relation')['response'].update(compatible=False),
        ]:
            stale = State(**s.to_json())
            change(stale)
            self.abstains(stale)

    def test_off_modes_and_old_guide_unchanged(self):
        s = warehouse()
        value = dict(sentences=independent())
        plain = deliver(s, value, P1)
        for enabled in [False, 'true', 1, None]:
            test = deliver(s, value, dict(P1, pair_structure=enabled))
            self.assertEqual(test.calls, plain.calls)
            self.assertEqual(test.row, plain.row)
        for changes in [dict(enabled=False), dict(relation_completion=False), dict(relation_completion=1),
                        dict(relation_witnesses=True), dict(order='text_first'), dict(revision='original'),
                        dict(evidence_menu=True), dict(outcome_map='map'), dict(inline=True),
                        dict(inline_card_evidence=True), dict(reminder=True), dict(evidence_rebind=True),
                        dict(pair_guide=True), dict(pair_guide=1)]:
            with self.subTest(changes=changes):
                control = deliver(s, value, dict(P1, **changes), verify=False)
                other = deliver(s, value, dict(ON, **changes), verify=False)
                self.assertEqual(other.calls, control.calls)
                self.assertEqual(other.row, control.row)
                self.assertEqual(other.log.get('reason'), control.log.get('reason'))
                self.assertNotIn('pair_structure', other.log)
                if changes.get('pair_guide') is True:
                    self.assertEqual(sha256(other.calls[0][1]).hexdigest(),
                                     pair_guide.reconstruct(s)['guided_w1_sha256'])
        shared = deliver(s, value, shared=object(), verify=False)
        self.assertEqual(shared.log['reason'], 'relation_requires_plain_p1')
        self.assertEqual(shared.calls, [])
        implicit = ON.copy()
        del implicit['outcome_map']
        self.assertEqual(deliver(s, proposal(), implicit).calls, deliver(s, proposal()).calls)

    def test_existing_relation_completion_is_still_reachable_on_skip(self):
        s = warehouse()
        third = '99000000003'
        estimate = 'At Cedar scanner and manual sorting missed 6 and 8 parcels respectively.'
        s.docs[third] = dict(key=third, pmid=third, title='Cedar log', year=2021, abstract=estimate)
        s.answer.append(dict(text=estimate, spans=[third + '#a0']))
        s.evidence.append(third + '#a0')
        for i, (key, row) in enumerate([(A, s.answer[2]), (B, s.answer[1]), (third, s.answer[-1])]):
            doc = s.docs[key]
            code = f'NCT9900000{i}'
            doc['abstract'] += '\n' + code
            spans = Harness.spans_of(None, doc)
            s.spans.update({sp['id']: sp for sp in spans})
            anchor, = [sp['id'] for sp in spans if sp['text'] == code]
            s.events.insert(0, dict(stage='study_map', key=key, sources=[sp['id'] for sp in spans],
                                    name=doc['title'], registrations={code: [anchor]}, edges={},
                                    findings=[dict(result=row['spans'][:1])]))
        rows = [dict(uses=['U1'], text=OTHER), *independent(), dict(uses=['U4'], text=estimate)]
        rows[1]['text'] = FIRST.replace('At Alder', 'In Alder')
        test = self.compare(s, proposal(None, rows=rows), rows, local_no=[1])
        self.assertEqual(test.log['relation_completion']['status'], 'keep')
        self.assertEqual(test.audit['decision'], 'skip')
        self.assertEqual(test.audit['final_indices'], [2, 3, 4])
        self.assertEqual(len(test.row['references']), 3)

    def test_reconstruction_rejects_drift_and_late_inputs(self):
        s = warehouse()
        run = deliver(s, proposal())
        with self.assertRaises(ValueError):
            slot.reconstruct(run.state)
        with self.assertRaises(ValueError):
            slot.verify_delivery(s, run.state, structured=False)
        for change in [lambda t: t.events[-1]['uses'][0].__setitem__(0, 'U1'),
                       lambda t: t.events[-1]['pair_structure']['selected'].reverse(),
                       lambda t: t.events[-1]['pair_structure'].update(decision='skip'),
                       lambda t: t.events[-1]['first_draft'][0]['spans'].reverse(),
                       lambda t: t.events[-1]['candidate'][0].update(text=OTHER),
                       lambda t: t.events[-1].update(kept=[2, 3]),
                       lambda t: t.events[-1].update(final_indices=[1, 3]),
                       lambda t: t.answer.pop(),
                       lambda t: t.events.pop(-3)]:
            t = State(**run.state.to_json())
            change(t)
            with self.assertRaises(ValueError):
                slot.verify_delivery(s, t, structured=True)
        for tag, _ in run.calls:
            t = deepcopy(run.state)
            event(t, 'full_writer_' + tag)['request_sha256'] = 'bad'
            with self.assertRaises(ValueError):
                slot.verify_delivery(s, t, structured=True)

    def test_logged_candidate_substitution_is_unobservable_from_excerpts(self):
        # contrast_check records no independent candidate fingerprint. If the
        # trusted contrast ID itself changes, the unchanged excerpts cannot tell.
        s = warehouse()
        original = slot.reconstruct(s)
        event(s, 'contrast')['response'].update(left='C3')
        changed = slot.reconstruct(s)
        self.assertEqual(original['original_w1_sha256'], changed['original_w1_sha256'])
        self.assertEqual((original['pair'], changed['pair']), (PAIR, ['U1', 'U2']))
        test = deliver(s, proposal(None))
        self.assertEqual(test.audit['offered'], ['U1', 'U2'])
        self.assertEqual(test.audit['selected'], [])
        self.assertIsNone(test.audit['delivered_position'])

    def test_size_limits_and_no_projection(self):
        s = warehouse()
        only = self.compare(s, proposal(rows=[]), [dict(uses=PAIR, text=LINK)])
        self.assertEqual(only.audit['final_indices'], [1])
        for link, length in [(LINK, 9), (None, 10)]:
            rows = (independent()*5)[:length]
            flat = rows if not link else [dict(uses=PAIR, text=LINK), *rows]
            test = self.compare(s, proposal(link, rows=rows), flat)
            self.assertEqual(len(test.state.answer), 10)
        for answer in ([], [s.answer[-1]]):
            t = deepcopy(s)
            t.answer = answer
            self.abstains(t)
            self.assertIsNone(slot.reconstruct(t)['original_w1_sha256'])
        t = deepcopy(s)
        t.spans[A + '#a1']['id'] = 'broken'
        self.abstains(t)

    def test_no_slot_support_inferred_from_bad_or_missing_choices(self):
        s = warehouse()
        for value in (proposal(rows=[dict(uses=['U2'], text=' ')]), proposal(pair=['U1', 'U2'])):
            run = deliver(s, value)
            self.assertTrue(run.audit['fallback'])
            self.assertIsNone(run.audit['delivered_position'])
            self.assertEqual(run.calls[0][0], 'write')
            self.assertEqual(len(run.calls), 1)
            run.log['pair_structure'].update(selected=['U1', 'U2'])
            with self.assertRaises(ValueError):
                slot.verify_delivery(s, run.state, structured=True)

    def test_frozen_scientific_dependencies(self):
        # Captured from the allowlisted working sources at cf55a72. No Git,
        # ancestor source loading, service, or installed package archive.
        package = Path(writer.__file__).parent
        pins = {
            '_writer_contract.py': '021271fdfe2eecb925bd0ec5157bb48d55a746b090180d7c24b5ad4ea9a53f70',
            'comparison_completion.py': 'e1b42ceb81cf17d93cc4506cc905ba49019ef8b1ca7765c34aa5d783bb0af67e',
            'relation_completion.py': 'b492505a6cb8cfa529473e41819eaa7c42275318b95c78e39c4440bd1fee0810',
            'relation_witnesses.py': '38ee255a94e6f310f0533b83cef79e1afe221de6f6933c248f9e821b4fa6f017',
            'primary.py': '9a23043c94ae891be1c59d5c53773eb0b6c3f432d76794ed25809076629564b7',
            'reader.py': '0c298e23e2eb4d81ea6141c851c209a9b65c0fe460a2007b4123b9ff5e16a4f5',
            'grounding.py': '508830eab1c109bdb1ff5fe545a0255010457b722edf14f7f01e8b5c75047127',
            'intervals.py': 'ae979caadb374e05343948c2b86e06e760335e4769265c1671e51a35167b617a',
            'export.py': 'cd00999f10238a78b497c944f3bef964f8fc096f8c20fb81c7b9d37864d2e778',
            'pair_guide.py': 'b5966ec2cabce1337049b9539d194583ac01293e52dd9225d94b06400c8bea21',
            'corpus.py': 'f16da77b290d88b79dac3e67f594a36f9a376d6a5ee7489d79b4d68e862c5da4',
            'registry.py': '5b0c7c544acf6424937cd5d0192564bdf7299697c431c56ab5ecd4b6ba12e93d',
            'question_scope.py': 'c1acf1f5f6286e52cc52b5253d623aa63d3657937cd11447249878c54301d92b',
            'scope_synthesis.py': '9ed1dd1c8cf150f925920c1ca24caede888190970437d3456e4b43653da10d3a',
            'pipeline.py': 'b7a36cdb991f45ef53694f21d1fd527243a3f8cd512aaba4571f5bf2fff9ebe1',
            'dependency_audit.py': '620ad1242955798a8dfbb0c21dcb62be457d811bc4ea36144beceecf7a22069d',
            'pair_grounding.py': '5fd18457150ade503b1465522b1d66c05e51a5f12f277ae6f07a923135f7a08c',
            'evidence_policy.py': '294399d4aa2cf9b6912601ee30f841f3940b542ea2656c55a3583b3d2edc466a',
            'study_binding.py': '68f0783f39a3a78e76318219f25a3d4c84d05b48f827538b426f82629a9e1046',
            'report_reader.py': '6b5ad16d80236d61c9d771aa8ba8e4580f5d76f71829dd6b1b2cc12dd436b949',
            'study_context.py': '0cf0cf142d3af33dc2208a4638cbcb1e082ddf6bede20dd23c7b3ba121438646',
        }
        for name, digest in pins.items():
            self.assertEqual(sha256((package / name).read_bytes()).hexdigest(), digest, name)
        # Verify that only the W1 hook changed in full_writer. Do not execute
        # the control as a second module or consult historical objects.
        source = (package / 'full_writer.py').read_text()
        start = source.index('            pair = []\n')
        end = source.index('        else:\n            from experiments.outcome_map', start)
        original = source[:start] + """            if bind_summary and option.get('pair_guide') is True:
                from . import pair_guide
                system, _, _ = pair_guide.instruction(system, state, payload, aliases, excluded)
            draft = ask('write', system, payload, protocol.schema(payload, arm))
""" + source[end:]
        self.assertEqual(sha256(original.encode()).hexdigest(),
                         'fe230af20f9bd99977d13692d978b42a766cbd4021b6f33ca8358727c90d8fee')


def demonstrate():
    s = warehouse()
    veto = deepcopy(s)
    event(veto, 'contrast_check')['response'].update(supported=False)
    for name, state in [('shared_path', s), ('veto', veto)]:
        print(json.dumps(dict(case=name, **slot.reconstruct(state)), sort_keys=True))
    for name, link, votes in [('describe', LINK, {}), ('skip', None, {}),
                              ('local_veto', LINK, dict(local_no=[1])),
                              ('whole_veto', LINK, dict(whole_no=[1])),
                              ('unsafe', LINK, dict(safe=False, whole_no=[1]))]:
        rows = independent()
        flat = [dict(uses=PAIR, text=link), *rows] if link else rows
        control = deliver(s, dict(sentences=flat), P1, **votes)
        run = deliver(s, proposal(link), **votes)
        assert run.calls[1:] == control.calls[1:] and run.row == control.row
        print(json.dumps(dict(case=name, control_pair_positions=control.audit['pair_positions'],
                              downstream_equal=True, export_equal=True, **run.audit), sort_keys=True))


if sys.argv[1:] == ['--reconstruct']:
    demonstrate()
else:
    unittest.main()
