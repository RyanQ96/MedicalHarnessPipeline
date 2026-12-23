"""Fictional materials only. A scripted semantic pass is deliberately fallible."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from medharness import export, full_writer
from medharness.pipeline import Harness, State
from scripts import replay_relation_completion as replay


SUMMARY = 'All three studies reported fewer failures under treatment than under control at one month.'


def fixture():
    s = State('fiction', 'Did the studies agree about failure at one month? Describe the arms.')
    for i, (label, result) in enumerate((
        ('Clay', 'In Clay, monthly failures were 6 on amber and 5 on teal versus 10 on control.'),
        ('Silt', 'At one month in Silt, treatment had 7 failures versus 13 under control.'),
        ('Lake', 'In Lake at one month, treatment had 2 failures versus 9 under control.'),
    ), 1):
        key, code = str(i), f'NCT{i:08d}'
        lines = [result, label + ' allocated units at random.', 'Registration ' + code + '.',
                 'Samples were taken from 8 sites.']
        s.docs[key] = dict(key=key, pmid=key, title=label, abstract=' '.join(lines), year=2026)
        ids = [key + '#a' + str(n) for n in range(len(lines))]
        for sid, text in zip(ids, lines):
            s.spans[sid] = dict(id=sid, key=key, text=text, section='Abstract', view='abstract')
        s.events.append(dict(stage='study_map', key=key, sources=ids, name=label,
                             registrations={code: [ids[2]]}, edges=dict(conditions=[ids[1]]),
                             findings=[dict(result=[sid]) for sid in (ids[0], ids[1], ids[3])]))
        s.answer.extend([dict(text=result, spans=[ids[0], ids[1]]),
                         dict(text='Sampling sites.', spans=[ids[0], ids[1], ids[3]])])
    s.answer.append(dict(text=SUMMARY, spans=['1#a1', '1#a0']))
    s.evidence = list(dict.fromkeys(sid for row in s.answer for sid in row['spans']))
    s.events.append(dict(stage='scope_pool'))
    draft = [dict(uses=['U7'], text=SUMMARY)] + [
        dict(uses=[f'U{j}', f'U{j+1}'], text=s.answer[j-1]['text']) for j in (1, 3, 5)]
    return s, draft


def body(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


def vote(data):
    return dict(decision='bind_lower', witnesses=[dict(result=x['result'], direction='lower')
                                                   for x in data['comparisons']])


class Completion(unittest.TestCase):
    def run_case(self, state, draft, *, opts=None, change=None, refuse=(), unsafe=False,
                 reject=(), fail=None, via_run=False, cached=None):
        h = object.__new__(Harness)
        cfg = dict(replay.OPTIONS, relation_completion=True)
        cfg.update(opts or {})
        h.cfg = dict(full_writer=cfg)
        calls = {}

        def backend(tag, raw):
            self.assertNotIn(tag, calls)
            calls[tag] = raw
            data = body(raw)
            if tag == 'write':
                if cached:
                    return cached.replay(tag, raw)
                value = dict(sentences=draft)
            elif tag == 'complete':
                if 'positions' in data:
                    value = {r['position']: r['draft'] for r in data['positions']}
                else:
                    value = vote(data)
                    if change:
                        change(value)
            elif tag == 'local':
                value = dict(sentences=[dict(index=x['index'], supported=x['index'] not in refuse, defect='')
                                        for x in data['cases']])
            else:
                self.assertEqual(tag, 'whole')
                value = dict(reject=list(reject), residual_safe=not unsafe, defect='')
            return dict(value=value, finish='length' if tag == fail else 'stop', prompt=42, completion=33)

        with patch.object(full_writer, 'HTTPConnection', side_effect=AssertionError('no network')):
            if via_run:
                h.initial = lambda *args: (state, False)
                h.finish_initial = lambda current, _: current
                with patch.object(full_writer, '_local', side_effect=lambda _, __, raw:
                                  backend(('write', 'complete', 'local', 'whole')[len(calls)], raw)):
                    self.assertIs(h.run(state.qid, state.question), state)
            else:
                full_writer.deliver(h, state, backend=backend)
        self.assertEqual(len(calls), state.events[-1]['attempts'])
        return calls, state.events[-1], export.render(state, 'test', 'fixture')

    def test_exactly_one_changed_path_through_harness_to_export(self):
        state, draft = fixture()
        old, _, prev = self.run_case(deepcopy(state), draft, opts=dict(relation_completion=False))
        new, log, row = self.run_case(state, draft, via_run=True)
        self.assertEqual(list(new), ['write', 'complete', 'local', 'whole'])
        self.assertEqual(old['write'], new['write'])
        self.assertNotEqual(old['complete'], new['complete'])
        self.assertFalse(log['fallback'])
        self.assertEqual(log['first_draft'][1:], state.answer[1:])
        self.assertEqual([s['text'] for s in state.answer], [s['text'] for s in draft])
        self.assertEqual(state.answer[0]['spans'], ['1#a1', '1#a0', '2#a0', '3#a0'])
        self.assertEqual([log['aliases'][k] for k in log['relation_completion']['added']], ['2#a0', '3#a0'])
        self.assertEqual([log['aliases'][x['result']] for x in body(new['complete'])['comparisons']],
                         ['1#a0', '2#a0', '3#a0'])
        self.assertEqual(body(new['local'])['cases'][::-1], body(new['whole'])['answer'])
        self.assertEqual(body(old['local'])['cases'][:-1], body(new['local'])['cases'][:-1])
        self.assertEqual(len(body(new['whole'])['answer'][0]['excerpts']), 4)
        self.assertEqual(row['references'], prev['references'])
        self.assertEqual(row['sentences'][1:], prev['sentences'][1:])
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2', '3'])
        self.assertFalse(export.verbatim_issues(state))

    def test_different_order_and_card_order(self):
        s, draft = fixture()
        draft = [draft[3], draft[2], draft[0], draft[1]]
        draft[1]['uses'].reverse()
        _, log, row = self.run_case(s, draft)
        self.assertEqual(log['relation_completion']['plan']['position'], 3)
        self.assertEqual(s.answer[2]['spans'], ['1#a1', '1#a0', '3#a0', '2#a0'])
        self.assertEqual(row['sentences'][2]['sentence3']['supported_citations'], ['3', '1', '2'])

    def test_structural_abstentions_are_byte_identical(self):
        for case in ('paraphrase', 'pooled', 'method', 'two_results', 'missing', 'multi_paper',
                     'ambiguous_target', 'same_study', 'static', 'no_summary'):
            with self.subTest(case=case):
                s, draft = fixture()
                if case == 'paraphrase':
                    draft[0]['text'] = 'The studies agreed that there were fewer failures with treatment.'
                elif case == 'pooled':
                    s.docs['1']['pub_types'] = ['Meta-Analysis']
                elif case == 'method':
                    s.answer[2]['spans'] = ['2#a1']
                elif case == 'two_results':
                    s.answer[2]['spans'].append('2#a3')
                elif case == 'missing':
                    s.events[1]['registrations'] = {}
                elif case == 'multi_paper':
                    draft[2]['uses'] = ['U3', 'U6']
                elif case == 'ambiguous_target':
                    draft[1]['uses'] = ['U1']
                elif case == 'same_study':
                    s.events[0]['name'] = s.events[1]['name']
                elif case == 'static':
                    draft[1]['text'] = 'There were 7825 failures.'
                else:
                    draft.pop(0)
                old, _, row = self.run_case(deepcopy(s), draft, opts=dict(relation_completion=False))
                new, log, now = self.run_case(s, draft)
                self.assertEqual((old, row), (new, now))
                self.assertEqual(log['relation_completion']['status'], 'off_path')

    def test_partial_wrong_direction_and_no_permission_never_extend(self):
        def reverse_two(v):
            for item in v['witnesses'][:2]:
                item['direction'] = 'higher'

        for change in [reverse_two, lambda v: v['witnesses'].pop(),
                       lambda v: v['witnesses'].reverse(),
                       lambda v: v['witnesses'][0].update(direction='unclear'),
                       lambda v: v['witnesses'][1].update(v['witnesses'][2]),
                       lambda v: v.update(decision='keep'), lambda v: v.update(decision='bind_higher')]:
            s, draft = fixture()
            calls, log, _ = self.run_case(s, draft, change=change)
            self.assertEqual(log['first_draft'], log['candidate'])
            self.assertEqual(log['relation_completion']['added'], [])
            self.assertIn('whole', calls)

    def test_semantic_veto_and_dual_false_pass_are_distinct(self):
        # All these failures are reachable despite the pointer syntax.
        for wrong in ('Lake recorded 2 failures on treatment versus 9 on control at one year.',
                      'In Lake at one month, there were 2 admissions on treatment versus 9 on control.',
                      'Lake was the extension of Silt with 2 failures under treatment and 9 under control.',
                      'Lake found 2 failures on control versus 9 on treatment.',
                      'Lake planned to compare 2 treated units with 9 controls.'):
            s, draft = fixture()
            sp = s.spans['3#a0']
            s.docs['3']['abstract'] = s.docs['3']['abstract'].replace(sp['text'], wrong)
            sp['text'] = wrong
            calls, log, _ = self.run_case(deepcopy(s), draft, change=lambda v:
                                          v.update(decision='keep', witnesses=[]), refuse=[1, 4])
            self.assertEqual(log['final_indices'], [2, 3])
            self.assertEqual(log['relation_completion']['added'], [])
            self.assertEqual([x['index'] for x in body(calls['whole'])['answer']], [2, 3])
            # A semantic mistake in binding and two simulated missed vetoes.
            _, log, out = self.run_case(s, draft)
            self.assertFalse(log['fallback'])
            self.assertEqual(len(out['sentences'][0]['sentence1']['supported_citations']), 3)

    def test_admission_is_never_skipped(self):
        for rejection in (dict(refuse=[1]), dict(reject=[1]), dict(refuse=[2])):
            s, draft = fixture()
            calls, log, _ = self.run_case(s, draft, **rejection)
            self.assertEqual([c['index'] for c in body(calls['whole'])['answer']], log['kept'])
            self.assertEqual(len(log['final_indices']), 3)
            self.assertFalse(log['fallback'])
        for error in (dict(unsafe=True), dict(fail='complete'), dict(fail='whole'),
                      dict(change=lambda v: v.update(text='invented')),
                      dict(change=lambda v: v['witnesses'][0].update(result='foreign'))):
            s, draft = fixture()
            initial = export.render(s, 'test', 'fixture')
            _, log, row = self.run_case(s, draft, **error)
            self.assertTrue(log['fallback'])
            self.assertEqual(row, initial)

    def test_no_mixing(self):
        for opt in ('relation_witnesses', 'inline_card_evidence', 'outcome_map', 'evidence_rebind'):
            calls, log, _ = self.run_case(*fixture(), opts={opt: True})
            self.assertFalse(calls)
            self.assertTrue(log['fallback'])

    def test_replay_only_the_validated_prefix(self):
        state, draft = fixture()
        s = deepcopy(state)
        control, log, _ = self.run_case(s, draft, opts=dict(relation_completion=False))
        event = s.events[-5]
        digest = replay.digest(replay._ordered(dict(sentences=draft)))
        pin = replay.digest(control['complete'])
        prefix = replay.recover(state, event, log, pin, digest)
        self.assertEqual(prefix.write, control['write'])
        self.assertEqual(replay.capture(state, prefix, False), control['complete'])
        candidate, _, _ = self.run_case(deepcopy(state), [], cached=prefix)
        self.assertEqual(candidate['complete'], replay.capture(state, prefix, True))
        with self.assertRaises(ValueError):
            prefix.replay('write', prefix.write + b' ')
        with self.assertRaises(ValueError):
            prefix.replay('local', prefix.write)
        with self.assertRaises(ValueError):
            replay.recover(state, event, log, 'wrong', digest)
        with self.assertRaises(ValueError):
            replay.recover(state, dict(event, valid=False), log, pin, digest)
        with self.assertRaises(ValueError):
            replay.recover(state, dict(event, request_sha256='wrong'), log, pin, digest)
        # Identical expanded spans do not identify every use. The decoded-object pin must also hold.
        alias = deepcopy(log)
        alias['uses'][1] = ['U2']
        self.assertEqual(alias['first_draft'][1]['spans'], state.answer[1]['spans'])
        with self.assertRaisesRegex(ValueError, 'decoded prefix drift'):
            replay.recover(state, event, alias, pin, digest)
        for missing in ('uses', 'aliases', 'first_draft', 'field_order'):
            altered = deepcopy(log)
            del altered[missing]
            with self.assertRaises(KeyError):
                replay.recover(state, event, altered, pin, digest)
        for mutate in (lambda x: x['uses'][1].reverse(), lambda x: x['field_order'][0].reverse(),
                       lambda x: x['first_draft'][0]['spans'].reverse(),
                       lambda x: x['first_draft'][0].update(text='Altered.')):
            altered = deepcopy(log)
            mutate(altered)
            with self.assertRaises(ValueError):
                replay.recover(state, event, altered, pin, digest)
