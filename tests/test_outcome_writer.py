"""Synthetic P1 delivery through the real wire, binding, admission and renderer. No I/O."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from experiments.outcome_map import outcome_bridge as bridge
from medharness import _writer_contract as contract, comparison_completion, export, full_writer
from medharness.pipeline import Harness
from tests.test_preserve_revision import BOTH, NORTH, SOUTH, checkpoint


DRAFT = dict(sentences=[dict(uses=['U1'], text=NORTH), dict(uses=['U2'], text=SOUTH)])
LINK = dict(outcome='Relapse', left=['U1'], right=['U2'], relation='qualified')
ROW = dict(uses=['U2', 'U1'], text='The studies reported different outcomes.')


def receipt(state):
    payload, _, _ = full_writer.project(state)
    raw = contract.wire('write', contract.WRITE, payload, contract.schema(payload, 'B'))
    meta = dict(model=contract.QWEN, setting='qwen_off', ok=True, error=None, http_status=200,
                finish='stop', truncated=False, reasoning_chars=0, reasoning_tokens=0,
                prompt=75, completion=50, private='NEVER_FORWARD')
    return raw, json.dumps(dict(meta=meta, value=DRAFT)).encode()


class OutcomeWriter(unittest.TestCase):
    def setUp(self):
        self.state = checkpoint()
        self.state.answer.append(dict(text='Inactive lead.', spans=['101#a0']))
        self.shared = receipt(self.state)
        self.h = object.__new__(Harness)
        self.h.cfg = dict(full_writer=dict(enabled=True, order='uses_first', revision='preserve_explicit'),
                          llm=dict(model=contract.QWEN, base_url='http://127.0.0.1:18001'),
                          verifier=dict(model=contract.GPT, base_url='http://127.0.0.1:18002'))
        self.http = self.enterContext(patch.object(full_writer, 'HTTPConnection'))

    def exercise(self, variant, *, change=None, options=None, rows=None, via_run=False):
        state = deepcopy(self.state)
        cfg = dict(self.h.cfg['full_writer'], **(options or {}))
        if variant is not None:
            cfg['outcome_map'] = variant
        active = variant not in (None, 'off')
        calls = {}

        def backend(tag, raw):
            self.assertNotIn(tag, calls)
            self.assertNotIn(b'NEVER_FORWARD', raw)
            wire = json.loads(raw)
            calls[tag] = raw
            data = json.loads(wire['messages'][1]['content'])
            if tag == 'write':
                self.assertFalse(active)
                value = DRAFT
            elif tag == 'rewrite':
                case = dict(map=[LINK]) if variant == 'map' else {}
                case['sentences'] = rows or [ROW]
                value = json.dumps([case])
            elif tag == 'complete':
                self.assertEqual(wire['messages'][0]['content'], comparison_completion.PRESERVE_EXPLICIT)
                value = dict(sentence1=BOTH) if len(data['positions']) == 1 else dict(sentence1=NORTH, sentence2=SOUTH)
            elif tag == 'local':
                value = dict(sentences=[dict(index=c['index'], supported=True, defect='') for c in data['cases']])
            elif tag == 'whole':
                value = dict(reject=[], residual_safe=True, defect='')
            else:
                self.fail(tag)
            reply = dict(value=value, finish='stop', prompt=80, completion=40)
            reply.update((change or {}).get(tag, {}))
            return reply

        shared = self.shared if active else None
        with patch.dict(self.h.cfg, full_writer=cfg):
            if via_run:
                # Mock only the socket boundary, including raw assistant text on rewrite.
                self.h.initial = lambda *args: (state, False)
                self.h.finish_initial = lambda s, _: s
                response = self.http.return_value.getresponse.return_value
                response.status = 200

                def request(method, path, raw, headers):
                    tag = ('rewrite', 'complete', 'local', 'whole')[len(calls)]
                    reply = backend(tag, raw)
                    text = reply['value'] if tag == 'rewrite' else json.dumps(reply['value'])
                    choice = dict(message=dict(content=text), finish_reason=reply['finish'])
                    response.read.return_value = json.dumps(dict(model=json.loads(raw)['model'], choices=[choice],
                                                                  usage=dict(prompt_tokens=80, completion_tokens=40))).encode()

                self.http.return_value.request.side_effect = request
                self.assertIs(self.h.run(state.qid, state.question, shared_write=shared), state)
            else:
                full_writer.deliver(self.h, state, backend=backend, shared_write=shared)
        event = state.events[-1]
        rendered = export.render(state, 'test', 'offline')
        self.assertEqual(event['attempts'], len(calls))
        if event['fallback']:
            self.assertEqual(event['admitted'], [])
            self.assertEqual((state.answer, state.evidence), (self.state.answer, self.state.evidence))
            self.assertEqual(rendered, export.render(self.state, 'test', 'offline'))
        return calls, event, rendered

    def test_default_and_explicit_off(self):
        with patch.object(bridge, 'prepare', side_effect=AssertionError('not default')):
            a, b = self.exercise(None), self.exercise('off')
        self.assertEqual(list(a[0]), ['write', 'complete', 'local', 'whole'])
        self.assertEqual(a[0]['write'], self.shared[0])
        self.assertEqual(a[0], b[0])
        self.assertEqual(a[2], b[2])
        # Frozen synthetic wire and export from 3804204, not from either new arm.
        self.assertEqual(sha256(b''.join(a[0].values())).hexdigest(),
                         'c24cf1d488115352d1c75a8b15d4e1cda5d9a98c79a787b6fdabf02d009a9712')
        self.assertEqual(sha256(json.dumps(a[2]).encode()).hexdigest(),
                         '2ed9f106521cc59abb5f5888707bd0bb5d1a5e31e4ce85a4e63d4806e66136a1')
        for _, event, _ in (a, b):
            self.assertFalse(event['fallback'])
            self.assertNotIn('outcome_map', event)
            self.assertNotIn('shared_write', event)

    def test_one_shared_projection_independent_checks_and_verbatim_export(self):
        direct, baseline, control = self.exercise('direct')
        mapped, event, rendered = self.exercise('map', via_run=True)
        self.assertEqual(event['shared_write'], baseline['shared_write'])
        payload, _, _ = full_writer.project(self.state)
        req = bridge.prepare(payload, DRAFT, variant='map')
        for calls, system in [(direct, bridge.GEN), (mapped, req.system)]:
            self.assertEqual(list(calls), ['rewrite', 'complete', 'local', 'whole'])
            wire = json.loads(calls['rewrite'])
            self.assertEqual(wire['messages'], [dict(role='system', content=system), dict(role='user', content=req.user)])
            self.assertNotIn(b'Inactive lead', calls['rewrite'])
            self.assertNotIn(b'U3', calls['rewrite'])
            fields = wire['response_format']['json_schema']['schema']['items']['properties']
            self.assertEqual(list(fields), ['map', 'sentences'] if calls is mapped else ['sentences'])
            strict = req.schema['items']['properties']
            expected = deepcopy(strict)
            self.assertIs(expected['sentences']['items']['properties']['uses'].pop('uniqueItems'), True)
            if calls is mapped:
                for side in ('left', 'right'):
                    self.assertIs(expected['map']['items']['properties'][side].pop('uniqueItems'), True)
            else:
                del expected['map']
            self.assertEqual(json.dumps(fields), json.dumps(expected))
            self.assertEqual(req.schema['items']['properties'], strict)
            for tag in ('complete', 'local', 'whole'):
                self.assertEqual(calls[tag], direct[tag])
                self.assertNotIn(b'qualified', calls[tag])
        self.assertFalse(event['fallback'])
        self.assertEqual(event['pre_complete_diagnostics'][0]['full_rows'], [0])
        self.assertEqual(event['first_draft'][0]['text'], ROW['text'])
        self.assertEqual(event['admitted'], [dict(text=BOTH, spans=['202#a0', '202#a1', '101#a0', '101#a1'])])
        local = json.loads(json.loads(mapped['local'])['messages'][1]['content'])['cases']
        self.assertEqual(local, json.loads(json.loads(mapped['whole'])['messages'][1]['content'])['answer'])
        self.assertEqual(local[0]['text'], BOTH)
        self.assertEqual(local[0]['excerpts'], payload['sources'])
        self.assertEqual(rendered, control)
        self.assertEqual([r['record_id'] for r in rendered['references']], ['PMID: 202', 'PMID: 101'])
        self.assertNotIn('map', rendered)

    def test_no_live_regeneration_or_other_treatments(self):
        for option in [dict(inline=True), dict(reminder=True), dict(evidence_rebind=True),
                       dict(evidence_menu=True), dict(revision='original'), dict(order='text_first')]:
            self.assertFalse(self.exercise('map', options=option)[0])
        self.assertFalse(self.exercise('witness')[0])
        raw, record = self.shared
        for self.shared in (None, (raw + b' ', record), (raw, record.replace(b'"stop"', b'"length"')),
                            (raw, record.replace(b'"uses":', b'"uses":[],"uses":'))):
            self.assertFalse(self.exercise('direct')[0])

    def test_malformed_raw_inactive_or_binding_drift_never_reaches_completion(self):
        for variant in ('map', 'direct'):
            raw = json.dumps([dict(map=[LINK], sentences=[ROW]) if variant == 'map' else dict(sentences=[ROW])])
            for bad in (raw.replace('"uses":', '"uses":[],"uses":'), raw.replace('U2', 'U3'),
                        raw.replace(ROW['text'], 'x ' * 211), json.loads(raw)):
                calls, event, _ = self.exercise(variant, change=dict(rewrite=dict(value=bad)))
                self.assertEqual(list(calls), ['rewrite'])
                self.assertTrue(event['fallback'])
        with patch.object(full_writer, 'expand', return_value=[]):
            self.assertEqual(list(self.exercise('map')[0]), ['rewrite'])

    def test_wire_relaxation_does_not_change_local_checks(self):
        for variant in ('direct', 'map'):
            invalid = [dict(uses=['U1', 'U1'], text='A.'), dict(text='A.', uses=['U1'])]
            cases = [dict(sentences=[row]) for row in invalid]
            if variant == 'map':
                cases = [dict(map=[LINK], **case) for case in cases]
                for bad in (dict(LINK, left=['U1', 'U1']), dict(LINK, right=['U2', 'U2']),
                            dict(LINK, right=['U1'])):
                    cases.append(dict(map=[bad], sentences=[ROW]))
            for case in cases:
                with self.subTest(variant=variant, case=case):
                    calls, event, _ = self.exercise(variant, change=dict(rewrite=dict(value=json.dumps([case]))))
                    self.assertEqual(list(calls), ['rewrite'])
                    self.assertEqual(event['reason'], 'rewrite_failure')
                    self.assertEqual(event['error'], 'Invalid')
                    self.assertTrue(event['fallback'])

    def test_full_diagnostic_coverage_cannot_admit_a_failure(self):
        for change, last in [
            (dict(complete=dict(value=dict(sentence1='Relapse was 999.'))), 'complete'),
            (dict(local=dict(value=dict(sentences=[dict(index=1, supported=False, defect='x')]))), 'local'),
            (dict(whole=dict(value=dict(reject=[], residual_safe=False, defect='x'))), 'whole'),
            (dict(whole=dict(finish='length')), 'whole'),
        ]:
            calls, event, _ = self.exercise('map', change=change)
            self.assertEqual(list(calls)[-1], last)
            self.assertEqual(event['pre_complete_diagnostics'][0]['full_rows'], [0])
            self.assertTrue(event['fallback'])
        self.state.docs['101']['abstract'] = 'Different article text.'
        self.assertEqual(self.exercise('direct')[1]['reason'], 'non_verbatim')

    def test_no_partial_promotion_and_no_diagnostic_veto(self):
        partial = dict(whole=dict(value=dict(reject=[1], residual_safe=True, defect='x')))
        _, event, _ = self.exercise('map', rows=DRAFT['sentences'], change=partial)
        self.assertEqual(event['final_indices'], [2])
        self.assertTrue(event['fallback'])
        _, event, _ = self.exercise('map', rows=DRAFT['sentences'])
        self.assertEqual(event['pre_complete_diagnostics'][0]['review'], 'check_joint_expression')
        self.assertFalse(event['fallback'])
