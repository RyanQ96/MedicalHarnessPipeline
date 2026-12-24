"""Offline only: real Harness.run and Writer with synthetic retrieval and a fake transport."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import io
import json
from pathlib import Path
import sys
import tempfile
from threading import Barrier, Event, Lock
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medharness import pipeline as frozen
from scripts.batch04.dispatch import Broker, Fault, GPT, LocalPair, QWEN, Receipt, encode
from scripts.batch04.metrics import replay, summarize
from scripts.batch04.runner import execute, Harness, limits
from scripts.batch04.runtime import study_binding
from scripts.batch04.runtime.llm import LLM


def config():
    return dict(llm=dict(model=QWEN, base_url='http://127.0.0.1:10001'),
                verifier=dict(model=GPT, base_url='http://127.0.0.1:10002', reasoning_effort='low'),
                retrieval=dict(k_per_query=1, docs=1), select=dict(spans=2, max_per_doc=2),
                compose=dict(min_sentences=1, max_sentences=2), policy=dict(name='s0'),
                full_writer=dict(enabled=True, order='uses_first'), team_id='team', submission_id='dry')


def response(ticket, value, finish='stop', model=None):
    msg = dict(role='assistant', content=encode(value))
    return Receipt(ticket, 200, encode(dict(model=model or ticket.model, id=ticket.key,
                   choices=[dict(message=msg, finish_reason=finish)],
                   usage=dict(prompt_tokens=17, completion_tokens=8))).encode())


def statement(qid):
    return f'{qid} showed a measurable decrease in symptoms.'


class FakeIndex:
    def search(self, query, k, must):
        return [dict(pmid='123', title='', abstract=statement(query), year=2001)]


class SyntheticHarness(Harness):
    builds = 0

    def __init__(self, cfg):
        type(self).builds += 1
        self.cfg = cfg
        self.pubmed, self.pmc = FakeIndex(), None
        self.llm = LLM(**cfg['llm'])

    def finalize(self, state):
        # Simulate the new verifier clients in nested paper pools. Both children use
        # identical local position IDs across questions, and finish out of order.
        verifier = study_binding.LLM(**self.cfg['verifier'])

        def one(n):
            messages = [dict(role='user', content=f'{state.qid}:{n}')]
            value, usage = verifier.chat(messages, {'type': 'object'})
            if value['stamp'] != messages[0]['content']:
                raise ValueError('wrong response')
            return usage
        with ThreadPoolExecutor(2) as pool:
            for usage in pool.map(one, [1, 2]):
                state.log('synthetic_nested', time.time(), usage)
        state.log('check_revision', time.time(), valid=False)  # scientific veto is not a transport error
        return super().finalize(state)


class FakePair:
    def __init__(self):
        self.tickets, self.lock = [], Lock()

    def __call__(self, ticket, raw):
        with self.lock:
            self.tickets.append(ticket)
        body = json.loads(raw)
        qid = ticket.qid
        content = body['messages'][-1]['content']
        if qid not in content:
            raise AssertionError('cross-question request')
        if ticket.tag == 'write':
            value = dict(sentences=[dict(uses=['U1'], text=statement(qid))])
        elif ticket.tag == 'local':
            value = dict(sentences=[dict(index=1, supported=True, defect='')])
        elif ticket.tag == 'whole':
            value = dict(reject=[], residual_safe=True, defect='')
        elif ticket.model == GPT:
            if body.get('reasoning_effort') != 'low' or 'chat_template_kwargs' in body:
                raise AssertionError('bad verifier wire')
            value = dict(stamp=content)
        elif ticket.ordinal == 1:
            value = dict(facets=[qid], queries=[qid], min_year=None)
        else:
            value = dict(sentences=[dict(text=statement(qid), evidence=['E1'])])
        return response(ticket, value)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        root = ROOT / 'data/local/timing'
        root.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / 'batch'
        self.pairs = [(f'Example{n}', f'Example{n}') for n in range(6)]
        self.cfg = config()

    def run_fake(self, backend, **kw):
        return execute(self.cfg, self.pairs, self.out, limits(**kw), backend, factory=SyntheticHarness)

    def lines(self, name):
        return [json.loads(line) for line in (self.out / name).read_text().splitlines()]

    def test_order_nested_calls_backpressure_and_replay(self):
        both = Barrier(2, timeout=5)
        later = Event()
        fake = FakePair()
        before = SyntheticHarness.builds

        def backend(ticket, raw):
            if ticket.qid in ('Example0', 'Example1') and ticket.ordinal == 1:
                both.wait()
                if ticket.qid == 'Example0':
                    self.assertTrue(later.wait(5))
            if ticket.qid == 'Example2' and ticket.ordinal == 1:
                later.set()
            return fake(ticket, raw)

        report = self.run_fake(backend, workers=2, qwen=2, verifier=1)
        self.assertEqual(report['valid'], 6, self.lines('errors.jsonl'))
        self.assertEqual(SyntheticHarness.builds - before, 1)
        self.assertIsNone(report['within_60s'])
        self.assertEqual(report['models'][QWEN]['peak'], 2)
        self.assertEqual(report['models'][GPT]['peak'], 1)
        self.assertEqual(report['models'][GPT]['prompt'], 6 * 4 * 17)
        self.assertEqual(report['models'][QWEN]['completion'], 6 * 3 * 8)
        self.assertEqual(report, replay(self.out))
        self.assertEqual(len({t.index for t in fake.tickets}), 42)
        self.assertNotEqual(frozen.LLM, LLM)
        self.assertNotIn('dispatch', self.cfg['verifier'])
        self.assertTrue(self.cfg['full_writer']['enabled'])
        details = self.lines('questions.jsonl')
        self.assertLess(details[1]['end_s'], details[0]['end_s'])
        for (qid, _), row in zip(self.pairs, self.lines('answers.jsonl'), strict=True):
            self.assertEqual(row['metadata']['info_need_id'], qid)
            self.assertEqual(row['sentences'][0]['sentence1']['text'], statement(qid))
            self.assertEqual(row['references'][0]['ref_excerpt'], statement(qid))
            self.assertEqual(sorted(t.ordinal for t in fake.tickets if t.qid == qid), list(range(1, 8)))
        log = self.lines('requests.jsonl')
        self.assertNotIn('symptoms', repr(log))
        log[1]['qid'] = 'Example5'
        with self.assertRaises(Fault):
            summarize(self.lines('batch.json')[0], details, log)
        with (self.out / 'requests.jsonl').open('a') as f:
            f.write('\n')
        with self.assertRaisesRegex(Fault, 'artifact_mismatch'):
            replay(self.out)

    def test_isolation_no_retry_including_swallowed_writer_fault(self):
        fake = FakePair()

        def backend(t, raw):
            reply = fake(t, raw)
            if t.qid == 'Example0' and t.ordinal == 2:
                return response(t, {}, finish='length')
            if t.qid == 'Example1' and t.tag == 'local':
                return replace(reply, ticket=replace(t, qid='Example2'))
            if t.qid == 'Example2' and t.tag == 'whole':
                return replace(reply, ticket=replace(t, ordinal=t.ordinal - 1))
            if t.qid == 'Example3' and t.ordinal == 1:
                return response(t, {}, model=GPT)
            if t.qid == 'Example4' and t.ordinal == 1:
                return replace(reply, status=503)
            return reply

        result = self.run_fake(backend)
        self.assertEqual(result['valid'], 1)
        self.assertEqual(result['amortized_s'], result['batch_wall_s'])
        self.assertEqual([q['error'] for q in self.lines('errors.jsonl')],
                         ['unfinished', 'wrong_ticket', 'wrong_ticket', 'wrong_model', 'http_failure'])
        self.assertEqual([q['attempts'] for q in self.lines('questions.jsonl')], [2, 6, 7, 1, 1, 7])
        self.assertEqual([bool(r['sentences']) for r in self.lines('answers.jsonl')], [False] * 5 + [True])
        self.assertEqual(result['models'][QWEN]['unknown_usage'], 2)
        # Exercise the real-mode admission predicate on a synthetic ledger ONLY.
        meta = dict(self.lines('batch.json')[0], mode='local_pair', external_start=True)
        gate = summarize(meta, self.lines('questions.jsonl'), self.lines('requests.jsonl'))
        self.assertFalse(gate['clean'])
        self.assertIs(gate['within_60s'], False)
        self.assertEqual(gate['amortized_s'], result['batch_wall_s'])

    def test_budget_and_zero_denominator(self):
        r = self.run_fake(FakePair(), budget=1)
        self.assertEqual(r['valid'], 0)
        self.assertIsNone(r['amortized_s'])
        self.assertIsNone(r['valid_latency']['p95_s'])
        self.assertEqual(r['models'][QWEN]['dispatched'], 6)
        self.assertEqual({q['error'] for q in self.lines('errors.jsonl')}, {'budget'})
        with self.assertRaises(FileExistsError):
            self.run_fake(FakePair())

    def test_startup_and_export_time_in_denominator(self):
        now = time.monotonic()
        result = execute(self.cfg, self.pairs, self.out, limits(), FakePair(), factory=SyntheticHarness,
                         origin=now - 100, runner_start=now, external_start=True)
        self.assertGreaterEqual(result['startup_s'], 100)
        self.assertGreaterEqual(result['amortized_s'], 100 / 6)
        self.assertAlmostEqual(result['batch_wall_s'], sum(result[k] for k in
                               ('startup_s', 'admission_s', 'drain_s', 'export_and_close_s')))
        self.assertIsNone(result['within_60s'])

    def test_fatal_ambiguous_timeout_no_further_dispatch(self):
        def timeout(t, raw):
            raise TimeoutError('unknown outcome')
        result = self.run_fake(timeout, workers=1)
        self.assertEqual(result['fatal'], 'TimeoutError')
        self.assertEqual(result['failed'], 6)
        self.assertEqual(result['models'][QWEN]['attempts'], 1)

    def test_preflight_and_never_load_for_invalid_ids(self):
        for pairs in [[], [('x', 'a'), ('x', 'b')], [('../x', 'x')]]:
            with self.assertRaises(Fault):
                execute(self.cfg, pairs, self.out, limits(), FakePair(), factory=SyntheticHarness)
        self.assertFalse(self.out.exists())
        self.cfg['llm']['base_url'] = 'https://invalid.invalid'
        with self.assertRaises(Fault):
            LocalPair(self.cfg, lambda: None)
        self.cfg['full_writer']['outcome_map'] = 'direct'
        with self.assertRaisesRegex(Fault, 'no_shared_tickets'):
            self.run_fake(FakePair())

    def test_setup_failure_counts_every_input(self):
        def fail(cfg):
            raise ValueError('synthetic failure')
        r = execute(self.cfg, self.pairs, self.out, limits(), FakePair(), factory=fail)
        self.assertEqual(r['fatal'], 'startup_ValueError')
        self.assertEqual(len(self.lines('answers.jsonl')), 6)
        self.assertEqual(r['valid'], 0)


class BrokerTests(unittest.TestCase):
    def test_no_queue_no_retry_no_slot_leak(self):
        entered, release = Event(), Event()
        calls = []

        def backend(ticket, raw):
            calls.append(ticket)
            entered.set()
            self.assertTrue(release.wait(5))
            return response(ticket, {'ok': True})

        broker = Broker(backend, io.StringIO(), limits(qwen=1, queue=0), time.monotonic())
        clients = [LLM(**config()['llm'], dispatch=broker.bind(q)) for q in ['x', 'y', 'z']]
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(clients[0].chat, [], {'type': 'object'})
            try:
                self.assertTrue(entered.wait(5))
                with self.assertRaisesRegex(Fault, 'queue_full'):
                    clients[1].chat([])
            finally:
                release.set()
            self.assertTrue(first.result()[0]['ok'])
        with self.assertRaisesRegex(Fault, 'question_stopped'):
            clients[1].chat([])
        with self.assertRaisesRegex(RuntimeError, 'retry'):
            clients[2].chat([], retries=2)
        clients[2].chat([])
        broker.close('z')
        with self.assertRaisesRegex(Fault, 'unbound'):
            clients[2].chat([])
        self.assertEqual(len(calls), 2)
        self.assertEqual(broker.inflight[QWEN], 0)


if __name__ == '__main__':
    unittest.main()
