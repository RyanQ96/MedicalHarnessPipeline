"""Synthetic end-to-end fixtures in data/local, never a model or production input."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))

from medharness import _writer_contract as contract, full_writer, reconsider, scope_synthesis as scope
from medharness.llm import LLM
from scripts import scope_pair as sp


def reply(req, index, value):
    r = dict(index=index, model=json.loads(req.raw)['model'], request=sp.digest(req.raw),
             prompt=100, completion=10, error=None, status=200, finish='stop', content=json.dumps(value))
    return sp.Observation(req, r)


def put(path, value):
    path.parent.mkdir(exist_ok=True, parents=True)
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    path.write_bytes(raw)
    return sp.digest(raw)


def build(folder, *, count=2, picks=('C1',), challenged=(), veto=(), empty=False, initial=()):
    """Simulate the source (ON) with production control flow and scripted public values."""
    cfg = dict(scope_synthesis=dict(view='G', complementary=True, guard_challenged_fills=True),
               focus=dict(max_sentences=10), llm=dict(model=contract.QWEN, temperature=0.0),
               verifier=dict(model=contract.GPT, reasoning_effort='low'),
               reconsider=dict(mode='check', confirm=True),
               full_writer=dict(enabled=True, order='uses_first', revision='preserve_explicit', outcome_map='off'))
    s = sp.State('Synthetic', 'Which observations apply?', done=['prior'])
    candidates, nodes = {}, {}
    for n in range(1, count + 1):
        k, sid = str(n), f'{n}#1'
        s.docs[k] = dict(key=k, title='Study ' + k, pmid=k, year=2020)
        s.spans[sid] = dict(id=sid, key=k, text='Excerpt ' + k, view='abstract', section='Results')
        s.log('study_map', time.time(), key=k, name='Trial ' + k)
        nodes[k] = s.events[-1]
        candidates['C'+k] = dict(text='Observation ' + k + '.', spans=[sid])
    s.answer = [candidates[i] for i in initial]
    s.evidence = ['1#1']
    pool = {} if empty else candidates
    facets = [dict(part='facet ' + i, ids=[i]) for i in pool]
    s.log('scope_review', time.time(), response=dict(facets=facets), error=None)
    s.log('scope_pool', time.time(), eligible=list(pool), candidates=candidates, facets=facets)
    pre = dict(pool=list(pool), nodes=list(nodes), view='G', events=len(s.events),
               answer=s.answer, done=s.done, evidence=s.evidence)
    shared = (pool, nodes, facets)
    anchor = sp.review(sp.Seed(s, shared, cfg))
    observations = [reply(anchor, 1, dict(facets=facets))]
    s.events[-2]['usage'] = observations[0].check()[1]
    violations = lambda ids: dict(violations=[dict(id=i, reason='unrelated') for i in ids])
    script = dict(scope_pick=dict(ids=list(picks)), scope_revision=violations(challenged),
                  scope_appeal=violations(veto), contrast=dict(left='C1', right='C2', kind='none', text=''),
                  recheck_source=dict(supported=False, reason='insufficient'),
                  recheck_scope=dict(request=0, line=0, reason='unrelated'))

    def record(state, role, stage, system, data, schema, limit):
        request = sp.wire(stage, role, system, data, schema, limit)
        obs = reply(request, len(observations)+1, script[stage])
        observations.append(obs)
        value, usage = obs.check()
        state.log(stage, time.time(), usage, response=value, error=None)
        return value

    h = SimpleNamespace(cfg=cfg, llm=cfg['llm'])
    with (patch.object(scope, 'LLM', dict), patch.object(reconsider, 'LLM', dict),
          patch.object(scope, '_call', record)):
        scope.finish(h, s, shared, 'G')
        merge = s.events[-1]
        reconsider.run(h, s)
    payload, _, _ = full_writer.project(s)
    writer = []
    if payload['cards']:
        raw = contract.wire('write', full_writer.instruction(cfg['full_writer']), payload, contract.schema(payload, 'B'))
        writer.append(dict(request=sp.digest(raw)))
        s.log('full_writer_write', time.time(), request_sha256=sp.digest(raw))
    s.log('full_writer', time.time(), original=s.answer, prior_evidence=s.evidence,
          reason='delivered' if writer else 'no_single_report')
    # Poison final answer/evidence/done to make any accidental use observable.
    s.answer, s.evidence, s.done = [], ['not-a-span'], ['after']
    for i, obs in enumerate(observations, 1):
        put(folder / f'upstream/requests/{i:05d}.request', obs.request.raw)
        put(folder / f'upstream/receipts/{i:05d}.json', obs.receipt)
    put(folder / 'run/manifest.json', dict(config=cfg, git=dict(commit=sp.BASE, dirty=False)))
    trace = put(folder / 'run/traces/Synthetic.json', s.to_json())
    prefix = put(folder / 'pre-merge.json', pre)
    return put(folder / 'settled.lock', dict(qid=s.qid, trace=trace, prefix=prefix, writer=writer,
               posts=len(observations)+len(writer), selected=merge['selected'], withheld=merge.get('withheld_fills', [])))


class ScopePairTest(unittest.TestCase):
    def setUp(self):
        local = ROOT / 'data/local'
        local.mkdir(parents=True, exist_ok=True)
        self.folder = Path(self.enterContext(TemporaryDirectory(dir=local)))
        for name in ('socket.socket.connect', 'urllib.request.urlopen', 'medharness.full_writer._local'):
            self.enterContext(patch(name, side_effect=AssertionError('network forbidden')))
        self.enterContext(patch.object(LLM, '__init__', side_effect=AssertionError('no model client')))

    def case(self, **kwargs):
        return sp.load_fresh(self.folder.name, build(self.folder, **kwargs))

    def test_no_objection_reuses_contrast_but_stops_at_write(self):
        pair = self.case(initial=['C2'])
        self.assertEqual([o.request.stage for o in pair.common], ['scope_pick', 'scope_revision', 'contrast'])
        self.assertFalse(pair.summary()['triggered'])
        self.assertEqual(pair.summary()['boundary'], 'same_next_unobserved')
        self.assertEqual(pair.off.pending.stage, 'full_writer_write')
        self.assertEqual(pair.off.state.done, ['prior'])
        self.assertEqual(pair.off.state.events[-1]['stage'], 'reconsider_action')
        self.assertEqual(pair.seed.state.answer[0]['text'], 'Observation 2.')
        self.assertEqual(pair.seed.state.evidence, ['1#1'])

    def test_challenge_on_direct_pick_does_not_trigger(self):
        pair = self.case(challenged=['C1'])
        self.assertFalse(pair.summary()['triggered'])
        self.assertEqual(pair.common[2].request.stage, 'scope_appeal')

    def test_trigger_changes_stage_and_suffix_can_step(self):
        pair = self.case(challenged=['C2'])
        self.assertEqual(pair.summary()['withheld'], ['C2'])
        self.assertEqual(pair.off.pending.stage, 'contrast')
        self.assertEqual(pair.on.pending.stage, 'full_writer_write')
        new = reply(pair.off.pending, 1, dict(left='C1', right='C2', kind='none', text=''))
        after = sp.advance(pair, guard=False, suffix=[new])
        self.assertEqual(after.pending.stage, 'full_writer_write')
        self.assertNotEqual(after.pending, pair.on.pending)
        draft = reply(after.pending, 2, dict(sentences=[dict(uses=['U1'], text='Observation 1.')]))
        self.assertEqual(sp.advance(pair, guard=False, suffix=[new, draft]).pending.stage, 'full_writer_complete')
        self.assertEqual(sp.advance(pair, guard=False).pending.stage, 'contrast')
        with self.assertRaises(sp.Invalid):
            sp.advance(pair, guard=True, suffix=[new])
        with self.assertRaises(sp.Invalid):
            sp.advance(pair, guard=False, suffix=[draft])

    def test_all_veto_rechecks_then_ends(self):
        pair = self.case(count=1, challenged=['C1'], veto=['C1'], initial=['C1'])
        self.assertEqual([o.request.stage for o in pair.common][-2:], ['recheck_source', 'recheck_scope'])
        self.assertEqual(pair.summary()['boundary'], 'both_ended')
        self.assertTrue(next(e for e in pair.on.state.events if e['stage'] == 'scope_merge')['fallback'])
        self.assertFalse(pair.on.state.answer)

    def test_two_equal_rechecks_after_trigger_do_not_imply_equivalence(self):
        pair = self.case(challenged=['C1', 'C2'], veto=['C1'], initial=['C1'])
        self.assertTrue(pair.summary()['triggered'])
        self.assertEqual([o.request.stage for o in pair.common][-2:], ['recheck_source', 'recheck_scope'])
        self.assertEqual(pair.summary()['boundary'], 'first_changed_request')
        self.assertIsNone(pair.on.pending)
        self.assertEqual(pair.off.pending.stage, 'full_writer_write')

    def test_only_fill_withheld_ends_on_one_side(self):
        pair = self.case(count=1, picks=[], challenged=['C1'], initial=['C1'])
        self.assertTrue(pair.summary()['triggered'])
        self.assertIsNone(pair.on.pending)
        self.assertEqual(pair.off.pending.stage, 'full_writer_write')

    def test_empty_pool(self):
        pair = self.case(empty=True)
        self.assertFalse(pair.common)
        self.assertEqual(pair.summary()['boundary'], 'both_ended')

    def test_contrast_bypassed_at_limit(self):
        pair = self.case(count=10, challenged=['C10'])
        self.assertEqual(pair.on.pending.stage, 'contrast')
        self.assertEqual(pair.off.pending.stage, 'full_writer_write')
        self.assertEqual(len(pair.common), 3)

    def test_gap_and_extra(self):
        pin = build(self.folder)
        for name in ['requests/00002.request', 'receipts/00003.json']:
            path = self.folder / 'upstream' / name
            data = path.read_bytes()
            path.unlink()
            with self.assertRaisesRegex(sp.Invalid, 'missing/extra'):
                sp.load_fresh(self.folder.name, pin)
            put(path, data)
            extra = path.with_name('00005' + path.suffix)
            put(extra, data)
            with self.assertRaisesRegex(sp.Invalid, 'missing/extra'):
                sp.load_fresh(self.folder.name, pin)
            extra.unlink()

    def test_wire_even_if_receipt_rehashed(self):
        pin = build(self.folder)
        for i in range(1, 5):
            path = self.folder / f'upstream/requests/{i:05d}.request'
            receipt = self.folder / f'upstream/receipts/{i:05d}.json'
            raw, r = path.read_bytes(), sp.read(receipt)
            put(receipt, dict(r, request=put(path, raw + b' ')))
            with self.assertRaisesRegex(sp.Invalid, 'wire mismatch|anchor drift'):
                sp.load_fresh(self.folder.name, pin)
            put(path, raw)
            put(receipt, r)

    def test_receipt_tampering(self):
        pin = build(self.folder, challenged=['C2'])
        receipt = self.folder / 'upstream/receipts/00004.json'
        r = sp.read(receipt)
        for change in [dict(index=3), dict(status=503), dict(finish='length'), dict(error='x'),
                       dict(model='other'), dict(prompt=101), dict(content=None), dict(extra=True),
                       dict(content='{"violations":[],"violations":[]}'),
                       dict(content='{"violations":[{"id":"C2","reason":"wrong"}]}'),
                       dict(content='{"violations":[],"x":"<think>"}')]:
            with self.subTest(change=change), self.assertRaises(sp.Invalid):
                put(receipt, dict(r, **change))
                sp.load_fresh(self.folder.name, pin)

    def test_required_appeal_cannot_be_a_frontier_or_duplicated(self):
        pair = self.case(challenged=['C2'])
        for invalid in (pair.common[:-1], pair.common + pair.common[-1:], pair.common[::-1]):
            with self.assertRaises(sp.Invalid):
                sp._walk(pair.seed, True, invalid)

    def test_pins_state_and_order(self):
        pin = build(self.folder, initial=['C2'])
        with self.assertRaises(sp.Invalid):
            sp.load_fresh(self.folder.name, '0'*64)
        with self.assertRaises(sp.Invalid):
            sp.load_fresh('../untrusted', pin)
        pre = self.folder / 'pre-merge.json'
        metadata = self.folder / 'settled.lock'
        original, meta = sp.read(pre), sp.read(metadata)
        for change in [dict(pool=['C2', 'C1']), dict(nodes=['2', '1']), dict(events=2), dict(answer=[])]:
            with self.subTest(change=change), self.assertRaises(sp.Invalid):
                altered = put(pre, dict(original, **change))
                sp.load_fresh(self.folder.name, put(metadata, dict(meta, prefix=altered)))


if __name__ == '__main__':
    unittest.main()
