"""Exercise the opt-in final stage with no model, network, index, target or answer-key access."""
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import cli, export, full_writer as writer, reconsider
from medharness.pipeline import Harness, State
from scripts import p7_inputs, p7_writer


def state_fixture():
    docs = {'101': dict(key='101', pmid='101', title='Study A', year=2017,
                       abstract='We studied adults. Scores rose.'),
            '202': dict(key='202', pmid='202', pmcid='PMC900', title='Study B', year=2018,
                       passages={'passage': {'text': 'Scores fell in children.'}})}
    spans = {}
    for sid, text, key in [('101#a0', 'We studied adults.', '101'), ('101#a1', 'Scores rose.', '101'),
                           ('PMC900:2.s1', 'Scores fell in children.', '202')]:
        spans[sid] = dict(id=sid, key=key, text=text, section='Abstract',
                          view='fulltext' if key == '202' else 'abstract')
    answer = [dict(text='Scores rose in adults.', spans=['101#a1', '101#a0']),
              dict(text='Existing cross-study comparison.', spans=['101#a1', 'PMC900:2.s1']),
              dict(text='Scores fell in children.', spans=['PMC900:2.s1'])]
    return State('D1', 'Compare outcomes.', docs=docs, spans=spans, answer=answer, evidence=['101#a1'])


class Reply:
    def __init__(self, change=None):
        self.calls = []
        self.change = change or {}

    def __call__(self, name, raw):
        tag = name.split('.')[-1]
        self.calls.append((tag, raw))
        wire = json.loads(raw)
        user = json.loads(wire['messages'][1]['content'])
        if tag == 'write':
            row = dict(text='Scores fell in children but rose in adults.', uses=['U2', 'U1'])
            order = wire['response_format']['json_schema']['schema']['properties']['sentences']['items']['properties']
            value = dict(sentences=[{k: row[k] for k in order}])
        elif tag == 'local':
            value = dict(sentences=[dict(index=v['index'], supported=True, defect='') for v in user['cases']])
        else:
            value = dict(residual_safe=True, reject=[], defect='')
        return dict(dict(finish='stop', value=value, prompt=80, completion=12), **self.change.get(tag, {}))


class WriterDelivery(unittest.TestCase):
    def setUp(self):
        self.state = state_fixture()
        self.cfg = dict(full_writer=dict(enabled=True, order='text_first'))
        self.harness = SimpleNamespace(cfg=self.cfg)
        # A failed stub must never reach a real service.
        guard = patch('medharness.full_writer.HTTPConnection', side_effect=AssertionError('network'))
        guard.start()
        self.addCleanup(guard.stop)

    def test_unchanged_if_disabled(self):
        saved = deepcopy(self.state)
        for option in ({}, {'enabled': False}):
            self.cfg['full_writer'] = option
            writer.deliver(self.harness, self.state)
            self.assertEqual(saved, self.state)

    def test_frozen_contract_equivalence(self):
        state = self.state
        rows = {str(n): s for n, s in enumerate(state.answer)}
        row = dict(qid=state.qid, question=state.question, selected=list(rows), eligible=list(rows),
                   candidates=rows, docs=state.docs, spans=state.spans)
        public, private = p7_inputs.project(row, p7_inputs.modules()[1])
        self.assertEqual(writer.project(state), (public, private['aliases'], [2]))
        old = Reply()
        result = p7_writer.execute(1, public, private, old)
        for arm, order in [('A', 'text_first'), ('B', 'uses_first')]:
            reply = Reply()
            def recorded(name, raw):
                if name.startswith(arm+'.'):
                    return reply(name, raw)
                return Reply()(name, raw)
            control = p7_writer.execute(1, public, private, recorded)
            self.assertEqual(result['arms'], control['arms'])
            actual = Reply()
            self.cfg['full_writer']['order'] = order
            current = deepcopy(state)
            writer.deliver(self.harness, current, backend=actual)
            self.assertEqual(actual.calls, reply.calls)
            self.assertEqual(current.answer, control['arms'][arm]['post_export']['sentence_support'])
            self.assertEqual(export.render(current, 'offline', 'development'),
                             control['arms'][arm]['post_export']['rendered'])
            self.assertEqual(current.events[-1]['original'], state.answer)
            self.assertEqual(current.events[-1]['excluded_positions'], [2])
            self.assertEqual(current.cost()['llm_calls'], 3)
            self.assertFalse(current.events[-1]['fallback'])
            self.assertNotIn('Existing cross-study', str(actual.calls))
            self.assertEqual(current.evidence, ['101#a1', 'PMC900:2.s1', '101#a0'])

    def test_revision_changes_only_writer_instruction(self):
        replies = [Reply(), Reply()]
        for rev, reply in zip(('original', 'claim_boundary'), replies, strict=True):
            self.cfg['full_writer'].update(order='uses_first', revision=rev)
            current = deepcopy(self.state)
            writer.deliver(self.harness, current, backend=reply)
            self.assertEqual(current.events[-1]['reason'], 'delivered')
            self.assertEqual(current.events[-1]['revision'], rev)
            self.assertEqual([tag for tag, _ in reply.calls], ['write', 'local', 'whole'])
        before, after = (reply.calls for reply in replies)
        self.assertEqual(before[1:], after[1:])
        old = json.loads(before[0][1])
        old['messages'][0]['content'] += writer.CLAIM_BOUNDARY
        self.assertEqual(json.dumps(old, ensure_ascii=False, separators=(',', ':')).encode(), after[0][1])
        self.assertNotEqual(before[0][1], after[0][1])

    def test_invalid_revision_no_request(self):
        for order, revision in [('uses_first', 'other'), ('text_first', 'claim_boundary')]:
            self.cfg['full_writer'].update(order=order, revision=revision)
            state = deepcopy(self.state)
            writer.deliver(self.harness, state)
            self.assertEqual(state.answer, self.state.answer)
            self.assertTrue(state.events[-1]['fallback'])
            self.assertEqual(state.events[-1]['attempts'], 0)

    def test_failure_returns_entire_original(self):
        for changes, attempts in [({'write': {'finish': 'length'}}, 1),
                                  ({'write': {'value': {'sentences': [{'text': 'Bad.', 'uses': ['U2','U2']}]}}}, 1),
                                  ({'write': {'value': {'sentences': [{'text': 'Bad.', 'uses': ['U3']}]}}}, 1),
                                  ({'local': {'value': {'sentences': []}}}, 2),
                                  ({'local': {'prompt': None}}, 2),
                                  ({'whole': {'value': dict(reject=[], residual_safe=False, defect='x')}}, 3),
                                  ({'whole': {'value': dict(reject=[2], residual_safe=True, defect='x')}}, 3)]:
            state = deepcopy(self.state)
            reply = Reply(changes)
            writer.deliver(self.harness, state, backend=reply)
            self.assertEqual(len(reply.calls), attempts)
            self.assertEqual(state.answer, self.state.answer)
            self.assertEqual(state.evidence, self.state.evidence)
            self.assertTrue(state.events[-1]['fallback'])
            self.assertEqual(state.events[-1]['admitted'], [])
            self.assertEqual(export.render(state,'T','B'), export.render(self.state,'T','B'))

    def test_no_cards_and_coordinate_corruption(self):
        for mode in ['none', 'comparison', 'invalid']:
            state = deepcopy(self.state)
            if mode == 'none':
                state.answer = []
            elif mode == 'comparison':
                state.answer = state.answer[1:2]
            else:
                state.docs['202']['pmcid'] = 'PMC991'
            original = deepcopy(state.answer)
            writer.deliver(self.harness, state)
            self.assertEqual(state.answer, original)
            self.assertEqual(state.events[-1]['attempts'], 0)
            self.assertTrue(state.events[-1]['fallback'])

    def test_cli_runs_after_late_actions_and_writes_actual_rows(self):
        for mode in ['off','on','timeout']:
            saved = deepcopy(self.state)
            cfg = cli.load_config('configs/w15_recheck.toml')
            cfg['run']['workers'] = 1
            if mode != 'off':
                cfg.update(self.cfg)
            def init(h, config):
                h.cfg = config
            def late(h, state):
                state.answer = deepcopy(saved.answer)
                state.events.append(dict(stage='late', seconds=0, usage=None))
            def llm(config, tag, raw):
                if mode == 'timeout':
                    raise TimeoutError('sensitive diagnostic not to be persisted')
                return Reply()(tag, raw)
            with TemporaryDirectory() as root, ExitStack() as stack:
                path = Path(root)
                state = deepcopy(saved)
                state.answer = state.answer[:1]
                stack.enter_context(patch.object(cli, 'load_config', return_value=cfg))
                stack.enter_context(patch.object(cli, 'load_questions', return_value=[(state.qid, state.question)]))
                stack.enter_context(patch.object(Harness, '__init__', init))
                stack.enter_context(patch.object(Harness, 'initial', return_value=(state, False)))
                stack.enter_context(patch.object(Harness, 'finish_initial', side_effect=lambda s, _:s))
                stack.enter_context(patch.object(reconsider, 'run', side_effect=late))
                transport = stack.enter_context(patch.object(writer, '_local', side_effect=llm))
                cli.cmd_run(SimpleNamespace(config='unused', questions='unused', qids=[], plans_from=None, out=root))
                self.assertFalse((path/'errors.jsonl').read_text())
                output = json.loads((path/'answers.jsonl').read_text())
                trace = json.loads((path/'traces/D1.json').read_text())
                self.assertFalse(trace['verbatim_issues'])
                self.assertEqual(trace['events'][0]['stage'], 'late')
                self.assertNotIn('sensitive diagnostic', str(trace))
                original = export.render(saved, cfg['team_id'], cfg['submission_id'])
                self.assertEqual(output == original, mode != 'on')
                self.assertEqual(transport.call_count, {'off':0, 'on':3, 'timeout':1}[mode])
                if mode != 'off':
                    event = trace['events'][-1]
                    self.assertEqual(event['original'], saved.answer)
                    self.assertEqual(event['fallback'], mode=='timeout')
                else:
                    self.assertEqual(len(trace['events']), 1)
