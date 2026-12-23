"""Invented inputs. Only the injected callback can supply replies."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from experiments import inline_cards as pair
from medharness import _writer_contract as wire, export, full_writer as fw
from medharness.pipeline import Harness
from tests.test_preserve_revision import NORTH, SOUTH, checkpoint


ON = dict(pair.OPTIONS, inline_card_evidence=True)
RENDER = ('test', 'offline', 'record_id')


def body(raw):
    return json.loads(json.loads(raw)['messages'][1]['content'])


def scripted(calls, *, refuse=(), reject=(), safe=True, change=None):
    def reply(tag, raw):
        if tag in calls:
            raise AssertionError('duplicate operation')
        calls[tag] = raw
        data = body(raw)
        if tag == 'write':
            value = dict(sentences=[dict(uses=['U1'], text=NORTH), dict(uses=['U2'], text=SOUTH)])
        elif tag == 'complete':
            value = dict(sentence1=NORTH, sentence2=SOUTH)
        elif tag == 'local':
            value = dict(sentences=[dict(index=c['index'], supported=c['index'] not in refuse,
                                         defect='') for c in data['cases']])
        elif tag == 'whole':
            value = dict(reject=list(reject), residual_safe=safe, defect='')
        else:
            raise AssertionError(tag)
        answer = dict(prompt=40, completion=20, finish='stop', value=value)
        answer.update((change or {}).get(tag, {}))
        return answer
    return reply


class InlineCards(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(fw, 'HTTPConnection', side_effect=AssertionError('no transport')))
        self.s = checkpoint()
        self.s.answer.append(dict(text='Inactive lead.', spans=['101#a0']))

    def test_baseline_and_equal_replies_preserve_real_downstream_bytes(self):
        default = dict(pair.OPTIONS)
        del default['outcome_map']
        calls, off, inline = {}, {}, {}
        a = pair._deliver(self.s, default, scripted(calls))
        b = pair._deliver(self.s, dict(pair.OPTIONS, inline_card_evidence=False), scripted(off))
        c = pair._deliver(self.s, ON, scripted(inline))
        self.assertEqual(calls, off)
        self.assertNotIn('inline_card_evidence', b.events[-1])
        # Pre-existing test_outcome_writer control frozen at 3804204.
        self.assertEqual(sha256(b''.join(calls.values())).hexdigest(),
                         'c24cf1d488115352d1c75a8b15d4e1cda5d9a98c79a787b6fdabf02d009a9712')
        self.assertEqual(list(inline), list(pair.CONTROL))
        self.assertNotEqual(off['write'], inline['write'])
        pair.compare(off['write'], inline['write'])
        for stage in ('complete', 'local', 'whole'):
            self.assertEqual(off[stage], inline[stage])
        for s in (a, b, c):
            self.assertFalse(s.events[-1]['fallback'])
            self.assertEqual((s.answer, s.evidence), (a.answer, a.evidence))
            self.assertEqual(export.render(s, *RENDER), export.render(a, *RENDER))
        self.assertTrue(c.events[-1]['inline_card_evidence'])
        self.assertEqual(sha256(json.dumps(export.render(c, *RENDER)).encode()).hexdigest(),
                         '2ed9f106521cc59abb5f5888707bd0bb5d1a5e31e4ce85a4e63d4806e66136a1')

    def test_shared_reversed_paths_and_cross_report_exclusion(self):
        self.s.question += ' "Δ"\nμg'
        row = self.s.answer[0]
        self.s.answer.append(dict(text=row['text'], spans=list(reversed(row['spans']))))
        self.s.answer.append(dict(text='Excluded.', spans=[row['spans'][0], self.s.answer[1]['spans'][0]]))
        before = deepcopy(self.s)
        a, b = pair._first(self.s, pair.OPTIONS), pair._first(self.s, ON)
        self.assertEqual(pair.compare(a, b), dict(cards=4, sources=4, edges=7))
        cards = body(b)['cards']
        self.assertEqual(cards[-1]['excerpts'], cards[0]['excerpts'][::-1])
        self.assertNotIn(b'Excluded.', b)
        self.assertEqual(before, self.s)

    def test_projection_rejects_invalid_paths(self):
        d, _, _ = fw.project(self.s)
        self.assertIs(fw.write_view({}, d), d)
        for defect in ('missing', 'repeat', 'orphan', 'cross'):
            bad = deepcopy(d)
            ids = bad['cards'][0]['source_ids']
            if defect == 'orphan':
                bad['sources']['unused'] = bad['sources'][ids[0]]
            else:
                ids.append(dict(missing='bad', repeat=ids[0], cross=d['cards'][1]['source_ids'][0])[defect])
            with self.assertRaises((ValueError, KeyError)):
                fw.write_view(ON, bad)

    def test_comparison_detects_mutations_even_when_source_set_is_identical(self):
        a, b = pair._first(self.s, pair.OPTIONS), pair._first(self.s, ON)
        for defect in ('report', 'order', 'source', 'prompt', 'schema'):
            obj, data = json.loads(b), body(b)
            card = data['cards'][0]
            if defect == 'report':
                card['report']['year'] += 1
            elif defect == 'order':
                card['excerpts'].reverse()
            elif defect == 'source':
                card['excerpts'][0]['text'] += '!'
            elif defect == 'prompt':
                obj['messages'][0]['content'] += '!'
            else:
                obj['response_format']['json_schema']['schema']['required'] = []
            obj['messages'][1]['content'] = wire.line(data)
            with self.assertRaises(ValueError):
                pair.compare(a, json.dumps(obj, ensure_ascii=False, separators=(',', ':')).encode())

    def test_outcome_map_double_enable_refused_before_shared_input_or_http(self):
        for variant in ('map', 'direct'):
            for shared in (None, (b'not to be read', b'not to be read')):
                h = object.__new__(Harness)
                h.cfg = dict(full_writer=dict(ON, outcome_map=variant))
                s = deepcopy(self.s)
                h.initial = lambda *args: (s, False)
                h.finish_initial = lambda state, _: state
                h.run(s.qid, s.question, shared_write=shared)
                self.assertEqual(s.events[-1]['reason'], 'inline_outcome_map_conflict')
                self.assertEqual(s.events[-1]['attempts'], 0)
                self.assertEqual(s.answer, self.s.answer)
                self.assertTrue(s.events[-1]['fallback'])

    def test_non_p1_combinations_stop_before_callback(self):
        for option in (dict(revision='complete_comparisons'), dict(order='text_first'),
                       dict(evidence_menu=True), dict(evidence_rebind=True),
                       dict(inline_card_evidence='true')):
            calls = {}
            s = pair._deliver(self.s, {**ON, **option}, scripted(calls))
            self.assertFalse(calls)
            self.assertTrue(s.events[-1]['fallback'])

    def test_restoration_does_not_feed_post_writer_data(self):
        e = [dict(stage='full_writer_' + name, valid=True, request_sha256=pin)
             for name, pin in pair.CONTROL.items()]
        e.append(dict(stage='full_writer', original=self.s.answer, prior_evidence=self.s.evidence,
                      revision='preserve_explicit', order='uses_first', attempts=4, candidate='poison'))
        trace = dict(vars(self.s), events=e, answer='poison', evidence='poison', plan='poison')
        restored = pair._restore(trace, dict(full_writer=pair.OPTIONS))
        self.assertEqual(restored, self.s)
        self.assertNotIn(b'poison', pair._first(restored, ON))
        for i in range(4):
            bad = deepcopy(trace)
            bad['events'][i]['request_sha256'] = 'drift'
            with self.assertRaises(ValueError):
                pair._restore(bad, dict(full_writer=pair.OPTIONS))

    def prepare(self, *, drift=False):
        expected = sha256(pair._first(self.s, ON)).hexdigest()
        plan = dict(pair=dict(I=dict(sha256='wrong' if drift else expected)))
        return patch.object(pair, '_prepare', return_value=(self.s, RENDER, plan, 'frozen'))

    def test_only_authorized_inline_path_can_reach_callback(self):
        calls = {}
        with self.prepare():
            for pin, backend in [('other', scripted(calls)), ('frozen', None)]:
                with self.assertRaises(ValueError):
                    pair.candidate(expected_plan=pin, backend=backend)
            self.assertFalse(calls)
            out = pair.candidate(expected_plan='frozen', backend=scripted(calls, refuse=(1,)))
        self.assertEqual(list(calls), list(pair.CONTROL))
        self.assertEqual(calls['write'], pair._first(self.s, ON))
        self.assertEqual([c['index'] for c in body(calls['whole'])['answer']], [2])
        self.assertEqual(out['delivered']['references'][0]['record_id'], 'PMID: 202')
        self.assertEqual(out['bindings'][0]['spans'], self.s.answer[1]['spans'])
        self.assertEqual(out['cost']['llm_calls'], 4)
        self.assertFalse(out['events'][-1]['fallback'])

    def test_non_admission_or_failed_stage_returns_exact_upstream(self):
        for failure, count in [
            (dict(change={'write': dict(finish='length')}), 1),
            (dict(change={'complete': dict(value={})}), 2),
            (dict(change={'local': dict(value={'sentences': []})}), 3),
            (dict(refuse=(1, 2)), 3), (dict(safe=False), 4), (dict(reject=(1, 2)), 4),
            (dict(change={'whole': dict(prompt=32000)}), 4)
        ]:
            with self.subTest(failure=failure), self.prepare():
                calls = {}
                out = pair.candidate(expected_plan='frozen', backend=scripted(calls, **failure))
                self.assertEqual(len(calls), count)
                self.assertTrue(out['events'][-1]['fallback'])
                self.assertEqual(out['bindings'], self.s.answer)
                self.assertEqual(out['delivered'], export.render(self.s, *RENDER))

    def test_first_request_drift_never_reaches_transport(self):
        calls = {}
        with self.prepare(drift=True), self.assertRaisesRegex(ValueError, 'request refused'):
            pair.candidate(expected_plan='frozen', backend=scripted(calls))
        self.assertFalse(calls)

    def test_transport_failure_is_not_a_second_attempt_or_a_new_answer(self):
        seen = []

        def timeout(tag, raw):
            seen.append(tag)
            raise TimeoutError('do not persist')

        with self.prepare():
            result = pair.candidate(expected_plan='frozen', backend=timeout)
        self.assertEqual(seen, ['write'])
        self.assertTrue(result['fallback'])
        self.assertEqual(result['reason'], 'write_failure')
        self.assertEqual(result['cost']['llm_calls'], 0)
        self.assertEqual(result['events'][-1]['attempts'], 1)
        self.assertNotIn('do not persist', repr(result))

    def test_two_report_sentence_and_fulltext_maintain_order(self):
        doc = self.s.docs['202']
        doc['pmcid'] = 'PMC301'
        full = 'PMC301:2.s1'
        doc['passages'] = {'2': {'text': SOUTH}}
        self.s.spans[full] = dict(key='202', id=full, text=SOUTH, view='fulltext', section='Results')
        self.s.answer[1]['spans'].insert(0, full)
        draft = dict(sentences=[dict(uses=['U2', 'U1'], text='Relapse rates varied.')])
        revised = dict(sentence1='Relapse rates varied.')
        calls = {}
        s = pair._deliver(self.s, ON, scripted(calls, change={'write': dict(value=draft),
                                                            'complete': dict(value=revised)}))
        self.assertFalse(s.events[-1]['fallback'])
        self.assertEqual(s.answer[0]['spans'], self.s.answer[1]['spans'] + self.s.answer[0]['spans'])
        self.assertEqual(body(calls['write'])['cards'][1]['excerpts'][0]['view'], 'fulltext')
        self.assertEqual(body(calls['complete'])['positions'][0]['excerpts'][0]['text'], SOUTH)
        row = export.render(s, *RENDER)
        self.assertEqual([r['record_id'] for r in row['references']], ['PMID: 202, PMCID: PMC301', 'PMID: 101'])
        self.assertEqual(row['sentences'][0]['sentence1']['supported_citations'], ['1', '2'])
        self.assertFalse(export.verbatim_issues(s))


if __name__ == '__main__':
    unittest.main()
