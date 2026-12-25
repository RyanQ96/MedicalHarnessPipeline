"""Warehouse contracts only. All replies are authored test inputs, never model observations."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from medharness import _writer_contract as p, export, full_merge as merge
from medharness.full_writer import deliver
from medharness.pipeline import State
from test_full_comparison import CFG, JOINT, warehouse


def positive(tag, body):
    if tag == 'merge_propose':
        return dict(decision='merge', text=JOINT)
    if tag == 'merge_loss':
        sides = {}
        for pair, label in zip(body['pairs'], ('northern depot', 'southern depot'), strict=True):
            result, source = pair['source_ids']
            sides[f"D{pair['tail']}"] = dict(result=result, draft_ok=True, completed_ok=True,
                                            side_supported=True, identity='carried',
                                            label=label, source=source)
        return dict(sides=sides, answers_gap=True, relation_supported=True,
                    coverage_safe=True, defect='')
    if tag == 'merge_local':
        return dict(sentences=[dict(index=c['index'], supported=True, defect='')
                               for c in body['cases']])
    if tag == 'merge_whole':
        return dict(reject=[], residual_safe=True, defect='')
    raise AssertionError(tag)


class Backend:
    def __init__(self, edits=None):
        self.edits = edits or {}
        self.raw, self.data = {}, {}

    def __call__(self, tag, raw):
        assert tag not in self.raw
        self.raw[tag] = raw
        body = json.loads(json.loads(raw)['messages'][1]['content'])
        self.data[tag] = body
        value = positive(tag, body)
        if tag in self.edits:
            self.edits[tag](value)
        return dict(prompt=123, completion=45, finish='stop', value=value)


def render(s):
    return export.render(s, 'toy', 'toy')


def check(case, source, backend, status, attempts):
    before = deepcopy(source)
    out = merge.step(source, backend)
    info = out.events[-1]
    case.assertEqual(source, before)
    case.assertEqual(out.events[:len(before.events)], before.events)
    case.assertEqual(out.evidence, before.evidence)
    case.assertEqual(info['stage'], 'full_merge')
    case.assertEqual(info['status'], status, info['reason'])
    case.assertEqual(info['attempts'], attempts)
    case.assertEqual(info['fallback'], status != 'accepted')
    case.assertEqual([c['tag'] for c in info['calls']], list(merge.STAGES[: attempts]))
    case.assertEqual(info['reserved'], sum([2048, 3072, 3072, 3072][: attempts]))
    case.assertEqual([e['stage'] for e in out.events[len(before.events):-1]],
                     list(merge.STAGES[: attempts]))
    if status != 'accepted':
        case.assertEqual(out.answer, before.answer)
        case.assertEqual(p.line(render(out)), p.line(render(before)))
    return out


def reversed_tail(count):
    """Unequal original and merged indices, first citations in the opposite order."""
    state = State('inventory', 'Did errors change in the same direction at these depots?')
    names, rows = [], []
    for k in range(1, count+1):
        key = str(k)
        name = 'Depot ' + chr(64+k)
        names.append(name)
        text = f'{name} logged 3 errors in March versus 6 in February.'
        sid = key + '#r'
        state.docs[key] = dict(key=key, pmid=key, title=name, year='2030', abstract=text)
        state.spans[sid] = dict(id=sid, key=key, view='abstract', section='', text=text)
        state.answer.append(dict(text=text, spans=[sid]))
        rows.append(dict(uses=[f'U{k}'], text=text))
    rows.extend(dict(uses=[f'U{i}'], text=f'{names[i-1]} logged fewer errors in March than February.')
                for i in reversed(range(1, count+1)))
    votes = dict(write=dict(sentences=rows),
                 complete={f'sentence{i}': row['text'] for i, row in enumerate(rows, 1)},
                 local=dict(sentences=[dict(index=i, supported=True, defect='')
                                       for i in range(1, len(rows)+1)]),
                 whole=dict(reject=[], residual_safe=True, defect=''))
    deliver(SimpleNamespace(cfg={'full_writer': CFG}), state, backend=lambda tag, raw:
            dict(prompt=1, completion=1, finish='stop', value=votes[tag]))
    return state, names


class Merge(unittest.TestCase):
    def setUp(self):
        self.state, self.control = warehouse()
        no_transport = patch('medharness.full_writer._local', side_effect=AssertionError)
        self.transport = no_transport.start()
        self.addCleanup(no_transport.stop)

    def tearDown(self):
        self.transport.assert_not_called()

    def run_case(self, edits=None, *, state=None, status='rejected', count=2):
        return check(self, state or self.state, Backend(edits), status, count)

    def test_proposal_to_export(self):
        backend = Backend()
        s = self.state
        out = check(self, s, backend, 'accepted', 4)
        self.assertEqual(out.answer[:-1], s.answer[:2])
        self.assertEqual(out.answer[-1], dict(text=JOINT, spans=['1#r', '1#c', '2#r', '2#c']))
        a, b = render(s), render(out)
        self.assertEqual(a['sentences'][:2], b['sentences'][:-1])
        self.assertEqual(a['references'], b['references'])
        self.assertEqual(b['sentences'][-1]['sentence3']['supported_citations'], ['1', '2'])
        self.assertEqual(a['response_str'].split('\nReferences\n')[1],
                         b['response_str'].split('\nReferences\n')[1])
        self.assertFalse(export.verbatim_issues(out))
        self.assertEqual(merge.eligibility(out)['pairs'], [])
        self.assertEqual(out.cost()['llm_calls'], s.cost()['llm_calls'] + 4)
        self.assertEqual(out.cost()['completion_tokens'], s.cost()['completion_tokens'] + 180)
        self.assertEqual(out.cost()['prompt_tokens'], s.cost()['prompt_tokens'] + 492)
        self.assertEqual(out.events[-1]['reserved'], 11264)
        self.assertEqual(len(out.events), len(s.events) + 5)
        self.assertEqual(out.events[-1]['pairs'], [[1, 3], [2, 4]])
        self.assertEqual(out.events[-1]['checks']['final_indices'], [1, 2, 3])

    def test_three_to_five_reports_and_nontrivial_order(self):
        for count in (3, 4, 5):
            state, names = reversed_tail(count)
            def backend(tag, raw):
                body = json.loads(json.loads(raw)['messages'][1]['content'])
                if tag == 'merge_propose':
                    text = ', '.join(reversed(names)) + ' each logged fewer errors in March than February.'
                    value = dict(decision='merge', text=text)
                elif tag == 'merge_loss':
                    sides = {f"D{x['tail']}": dict(result=x['source_ids'][0], draft_ok=True,
                              completed_ok=True, side_supported=True, identity='retained',
                              source='', label='') for x in body['pairs']}
                    value = dict(sides=sides, answers_gap=True, relation_supported=True,
                                 coverage_safe=True, defect='')
                else:
                    value = positive(tag, body)
                return dict(finish='stop', prompt=1, completion=1, value=value)
            out = check(self, state, backend, 'accepted', 4)
            self.assertEqual(out.answer[:-1], state.answer[:count])
            self.assertEqual(render(out)['references'], render(state)['references'])
            self.assertEqual(render(out)['sentences'][-1][f'sentence{count+1}']['supported_citations'],
                             list(map(str, range(count, 0, -1))))

    def test_no_public_value_on_failure_and_no_proposer_votes_to_review(self):
        marker = '<think>private-test-sentinel</think>'
        out = self.run_case({'merge_propose': lambda v: v.update(text=marker)}, status='failed', count=1)
        self.assertNotIn('private-test-sentinel', p.line(out.events))
        bad = deepcopy(self.state)
        bad.events[-1]['unused'] = 'historical-test-sentinel'
        bad.events[-2]['unused'] = 'historical-test-sentinel'
        b = Backend()
        check(self, bad, b, 'accepted', 4)
        self.assertNotIn(b'historical-test-sentinel', b''.join(b.raw.values()))

    def test_changes_to_reference_or_bibliography_block_publication(self):
        original = export.render
        for part in ('ref_excerpt', 'reference_id', 'record_id', 'bibliography'):
            def drift(state, *args):
                rendered = original(state, *args)
                if len(state.answer) == 3:
                    if part == 'bibliography':
                        rendered['response_str'] += ' altered'
                    else:
                        rendered['references'][0][part] += ' altered'
                return rendered
            with patch.object(export, 'render', drift):
                self.run_case(status='failed', count=4)

    def test_exact_native_wire_and_projection(self):
        backend = Backend()
        out = check(self, self.state, backend, 'accepted', 4)
        for i, (tag, role) in enumerate(zip(merge.STAGES, ['write', 'local', 'local', 'whole'])):
            raw = backend.raw[tag]
            wire = json.loads(raw)
            event = out.events[-5+i]
            self.assertEqual(event['request_sha256'], sha256(raw).hexdigest())
            self.assertEqual(event['role'], role)
            self.assertEqual(event['model'], p.QWEN if not i else p.GPT)
            self.assertEqual(event['cap'], p.CAP[role])
            self.assertTrue(event['valid'])
            self.assertEqual(wire['max_tokens'], p.CAP[role])
            self.assertEqual(wire['model'], event['model'])
            self.assertEqual(raw, p.wire(role, wire['messages'][0]['content'], backend.data[tag],
                                         wire['response_format']['json_schema']['schema']))
        d = backend.data['merge_propose']
        self.assertEqual(set(d), {'question', 'draft', 'completed', 'pairs', 'sources'})
        self.assertEqual([x['text'] for x in d['draft']],
                         [x['text'] for x in self.state.events[-1]['first_draft']])
        self.assertEqual([x['text'] for x in d['completed']], [x['text'] for x in self.state.answer])
        self.assertEqual(len(d['sources']), 4)
        loss = dict(backend.data['merge_loss'])
        final = loss.pop('proposed')
        self.assertEqual(loss, d)
        self.assertEqual(final[:-1], d['completed'][:2])
        self.assertEqual(final[-1]['text'], JOINT)
        actual = [dict(index=r['index'], text=r['text'],
                       excerpts={i: d['sources'][i] for i in r['source_ids']}) for r in final]
        self.assertEqual(backend.raw['merge_local'], p.wire('local', p.ATOM,
                                                           dict(cases=actual[::-1]), p.LOCAL))
        self.assertEqual(backend.raw['merge_whole'], p.wire('whole', p.WHOLE,
                         dict(question=self.state.question, answer=actual), p.GLOBAL))

    def test_explicit_backend_and_no_partial_baseline(self):
        with self.assertRaises(TypeError):
            merge.step(self.state)
        with self.assertRaises(TypeError):
            merge.step(self.state, None)
        for state in [warehouse(deny=[1])[0], warehouse(residual=False)[0]]:
            self.run_case(state=state, status='skipped', count=0)
        for key, bad in [('relation_completion', {'status': 'keep'}), ('comparison_fidelity', False),
                         ('fallback', True), ('kept', [1, 3, 4]), ('aliases', {})]:
            s = deepcopy(self.state)
            s.events[-1][key] = bad
            self.run_case(state=s, status='skipped', count=0)

    def test_abstain_and_invalid_proposal(self):
        self.run_case({'merge_propose': lambda v: v.update(decision='keep', text='')},
                      status='abstained', count=1)
        for bad in [dict(decision='keep'), dict(text=''), dict(text=' ', decision='merge'),
                    dict(spans=['1#r']), dict(decision='rewrite')]:
            self.run_case({'merge_propose': lambda v: v.update(bad)}, status='failed', count=1)
        for bad in [self.state.answer[0]['text'], 'Wrong shape', JOINT + '\n']:
            self.run_case({'merge_propose': lambda v: v.update(text=bad)}, count=1)

    def test_only_identification_can_migrate(self):
        def retained(v):
            for side in v['sides'].values():
                side.update(identity='retained', label='', source='')
        self.run_case({'merge_loss': retained}, state=warehouse(named=True)[0],
                      status='accepted', count=4)
        for change in [dict(identity='unsafe'), dict(identity='retained'), dict(source=''),
                       dict(label=''), dict(label='not present'), dict(label='depot'),
                       dict(label='southern'), dict(result=''), dict(result='S900')]:
            self.run_case({'merge_loss': lambda v: v['sides']['D3'].update(change)})
        for field in ['source', 'result']:
            self.run_case({'merge_loss': lambda v: v['sides']['D3'].update(
                {field: v['sides']['D4'][field]})})

    def test_whole_analysis_and_subgroup_are_different_semantic_decisions(self):
        whole = warehouse(population='Atlas covers only bulk crates at the northern depot.')[0]
        subset = warehouse(population='Atlas covers all crates at the northern depot. '
                           'Bulk crates were a subset with no separate significance test.')[0]
        text = JOINT.replace('Atlas at', 'Atlas for bulk crates at')
        edits = {'merge_propose': lambda v: v.update(text=text),
                 'merge_loss': lambda v: v['sides']['D3'].update(label='bulk crates')}
        self.run_case(edits, state=whole, status='accepted', count=4)
        edits['merge_loss'] = lambda v: v['sides']['D3'].update(identity='unsafe')
        out = self.run_case(edits, state=subset)
        self.assertEqual(out.events[-1]['reason'], 'unsafe_identity')

    def test_unique_counterexample_survives_rollback(self):
        for extra in [True, False]:
            s, _ = warehouse(extra=', but returns increased for rush shipments', retain_extra=extra)
            backend = Backend({'merge_loss': lambda v: v['sides']['D3'].update(draft_ok=False)})
            out = check(self, s, backend, 'rejected', 2)
            self.assertEqual(out.events[-1]['reason'], 'draft_ok')
            self.assertIn('rush shipments', backend.data['merge_loss']['draft'][2]['text'])
            self.assertEqual(extra, 'rush shipments' in s.answer[2]['text'])

    def test_any_loss_or_uncertainty_stops_before_admission(self):
        for field in ['draft_ok', 'completed_ok', 'side_supported']:
            for d in ['D3', 'D4']:
                self.run_case({'merge_loss': lambda v: v['sides'][d].update({field: False})})
        for field in ['answers_gap', 'relation_supported', 'coverage_safe']:
            self.run_case({'merge_loss': lambda v: v.update({field: False})})
        self.run_case({'merge_loss': lambda v: v.update(defect='unclear')})
        for key in ['D3', 'D4']:
            self.run_case({'merge_loss': lambda v: v['sides'].pop(key)}, status='failed')

    def test_title_is_not_a_result(self):
        s = deepcopy(self.state)
        s.spans['1#c']['view'] = 'title'
        reply = {'merge_loss': lambda v: v['sides']['D3'].update(result=v['sides']['D3']['source'])}
        out = self.run_case(reply, state=s)
        self.assertEqual(out.events[-1]['reason'], 'result_address')

    def test_static_prevents_any_residual(self):
        out = self.run_case({'merge_propose': lambda v: v.update(text=JOINT[:-1]+' by 88%.')})
        self.assertEqual(out.events[-1]['flags'][-1], ['unlocated_number'])

    def test_own_source_or_semantic_review_still_needed(self):
        wrong_order = JOINT.replace('northern', 'X').replace('southern', 'northern').replace('X', 'southern')
        veto = self.run_case({'merge_propose': lambda v: v.update(text=wrong_order)})
        self.assertEqual(veto.events[-1]['reason'], 'label_order_or_overlap')
        # Identity phrases in the expected order still cannot prove the right
        # attribution. Deliberately wrong semantic checks allow switched names.
        wrong = JOINT.replace('Atlas', 'X').replace('Birch', 'Atlas').replace('X', 'Birch')
        out = self.run_case({'merge_propose': lambda v: v.update(text=wrong)}, status='accepted', count=4)
        self.assertEqual(out.answer[-1]['text'], wrong)

    def test_recheck_every_row_and_reject_safe_residual(self):
        for i in range(3):
            self.run_case({'merge_local': lambda v: v['sentences'][i].update(supported=False)}, count=3)
            self.run_case({'merge_whole': lambda v: v.update(reject=[i+1])}, count=4)
        self.run_case({'merge_whole': lambda v: v.update(residual_safe=False)}, count=4)
        self.run_case({'merge_local': lambda v: v['sentences'][0].update(defect='uncertain')}, count=3)
        self.run_case({'merge_whole': lambda v: v.update(defect='unresolved')}, count=4)

    def test_malformed_votes_are_failures(self):
        for x in [1, 4, 3.0, True]:
            self.run_case({'merge_local': lambda v: v['sentences'][0].update(index=x)},
                          status='failed', count=3)
        for x in [[1, 1], [4], [0], [1.0]]:
            self.run_case({'merge_whole': lambda v: v.update(reject=x)}, status='failed', count=4)
        self.run_case({'merge_local': lambda v: v['sentences'].pop()}, status='failed', count=3)

    def test_meter_and_transport_failure_no_retry(self):
        for n, target in enumerate(merge.STAGES, 1):
            for bad in [None, dict(finish='length'), dict(prompt=True), dict(completion=0),
                        dict(completion=p.CAP[merge.ROLES[target]]+1), dict(prompt=32768),
                        dict(value={}), dict(value=None)]:
                base = Backend()
                def fail(tag, raw):
                    receipt = base(tag, raw)
                    if tag == target:
                        if bad is None:
                            raise TimeoutError('sensitive string')
                        receipt.update(bad)
                    return receipt
                out = check(self, self.state, fail, 'failed', n)
                self.assertEqual(len(base.raw), n)
                self.assertFalse(out.events[-2]['valid'])
                self.assertNotIn('sensitive string', p.line(out.events[-1]))

    def test_context_exact_cap_and_export_error(self):
        base = Backend()
        def exact(tag, raw):
            cap = p.CAP[merge.ROLES[tag]]
            return dict(base(tag, raw), prompt=32768-cap, completion=cap)
        check(self, self.state, exact, 'accepted', 4)
        with patch.object(merge, '_export_check', side_effect=ValueError):
            self.run_case(status='failed', count=4)


if __name__ == '__main__':
    unittest.main()
