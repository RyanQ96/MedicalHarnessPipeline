"""Integration with actual fast_core and a tiny synthetic Tantivy index. Never starts a service.

After integration use this checkout. Before integration FAST04_TEST_CORE may name
an authorized adjacent checkout: import only the three listed source files from it.
"""
from dataclasses import replace
import importlib.util
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from threading import Barrier, Lock
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tantivy
from medharness import index
from scripts.batch04.dispatch import Broker, Fault, GPT, LocalPair, QWEN, Receipt, encode
from scripts.batch04.metrics import replay, summarize
from scripts.batch04.runner import Harness, execute, limits


def fixture_cfg(path, admission):
    cfg = dict(llm=dict(model=QWEN, base_url='http://127.0.0.1:32571', thinking=False),
               retrieval=dict(k_per_query=2, use_pmc=False), paths=dict(pubmed_index=str(path)),
               expansion=dict(k_per_query=2), fast=dict(enabled=True, admission=admission),
               team_id='dry', submission_id='only')
    if admission == 'gpt':
        cfg['verifier'] = dict(model=GPT, base_url='http://127.0.0.1:32572', reasoning_effort='low')
    return cfg


def source(q):
    return f'{q} produced a measurable change in the synthetic endpoint.'


def make_index(folder, questions):
    folder.mkdir()
    ix = tantivy.Index(index.pubmed_schema(), path=str(folder))
    writer = ix.writer(20_000_000, 1)
    for i, (qid, _) in enumerate(questions):
        writer.add_document(index._doc(pmid=str(401 + i), title=qid, abstract=source(qid), year=2018))
        writer.add_document(index._doc(pmid=str(801 + i), title=f'Secondary{i}',
                                       abstract=source(f'Secondary{i}'), year=2019))
    writer.commit()
    writer.wait_merging_threads()


class FakeFast:
    def __init__(self, admission, fault=None):
        self.admission, self.fault = admission, fault
        self.ready = Barrier(4, timeout=5)
        self.calls = []
        self.lock = Lock()

    def __call__(self, t, raw):
        with self.lock:
            self.calls.append(t)
        body = json.loads(raw)
        stage = t.tag.removeprefix('fast_')
        q = t.qid
        model = GPT if self.admission == 'gpt' and stage in ('local', 'whole') else QWEN
        if body['model'] != model or t.model != model or q not in body['messages'][-1]['content']:
            raise AssertionError('wrong route or state')
        if stage == 'plan':
            self.ready.wait()  # all four enter initial retrieval at once
            value = dict(queries=[q], facets=[q], min_year=None)
        elif stage == 'screen':
            value = dict(reports=['D1'])
        elif stage == 'read':
            report, = json.loads(body['messages'][-1]['content'])['reports']
            if report['lines']['S1'][1] != source(q):
                raise AssertionError('other question evidence')
            value = dict(observations=[dict(facet='F1', outcome='symptoms', comparison='synthetic',
                                            result=['S1'], context=[], text=source(q))], search=[])
            if self.fault == 'supplement':
                value['search'] = [dict(kind='missing', facet='F1', need='extra check',
                                        query=f'{q} Secondary{q[-1]} context')]
        elif stage == 'supplement':
            report, = json.loads(body['messages'][-1]['content'])['reports']
            if report['lines']['S2'][1] != source('Secondary' + q[-1]):
                raise AssertionError('supplement mixed with primary or another question')
            value = dict(observations=[])
        elif stage == 'write':
            value = dict(sentences=[dict(uses=['U1'], text=source(q))])
        elif stage == 'local':
            value = {'D1': 'ok'}
        elif stage == 'whole':
            value = dict(reject=[], residual_safe=True, defect='')
        else:
            raise AssertionError('unexpected stage')
        finish = 'stop'
        if self.fault and q == 'Fiction0':
            if stage == 'local' and self.fault == 'foreign':
                t = replace(t, qid='Fiction1')
            if stage == 'write' and self.fault == 'length':
                finish = 'length'
            if stage == 'whole' and self.fault == 'reject':
                value['residual_safe'] = False
        result = dict(model=t.model, id=t.key,
                      choices=[dict(message=dict(role='assistant', content=encode(value)), finish_reason=finish)],
                      usage=dict(prompt_tokens=100 + 10 * int(q[-1]) + t.ordinal, completion_tokens=t.ordinal))
        return Receipt(t, 200, encode(result).encode())


class FastContractTests(unittest.TestCase):
    def test_no_verifier_endpoint_or_fallback_route_in_qwen_mode(self):
        cfg = fixture_cfg(Path('.'), 'qwen')
        pair = LocalPair(cfg, lambda: None)
        self.assertEqual(set(pair.endpoints), {QWEN})
        self.assertEqual(set(LocalPair(fixture_cfg(Path('.'), 'gpt'), lambda: None).endpoints), {QWEN, GPT})
        for admission, model, tag in [('qwen', GPT, 'local'), ('gpt', QWEN, 'whole'), ('gpt', GPT, 'read')]:
            ledger = io.StringIO()
            broker = Broker(None, ledger, limits(), time.monotonic(), admission)
            with self.assertRaisesRegex(Fault, 'invalid_fast_route'):
                broker.bind('x')('fast_' + tag, encode(dict(model=model)).encode())
            self.assertEqual(ledger.getvalue(), '')


@unittest.skipUnless(os.environ.get('FAST04_TEST_CORE') or (ROOT / 'medharness/fast_core.py').is_file(),
                     'joint test requires the fast-core commit or explicit test checkout')
class JointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = ROOT / 'data/local/timing'
        temp.mkdir(exist_ok=True, parents=True)
        scratch = tempfile.TemporaryDirectory(dir=temp)
        cls.addClassCleanup(scratch.cleanup)
        cls.root = Path(scratch.name)
        cls.factory = Harness
        if override := os.environ.get('FAST04_TEST_CORE'):
            private = cls.root / 'fixture01'
            private.mkdir()
            for name in ('pipeline.py', 'fast_core.py', 'fast_evidence.py'):
                (private / name).write_bytes((Path(override) / 'medharness' / name).read_bytes())
            # Resolve every other dependency from this checkout. Never replace a
            # loaded module, change another tree, or mount its configs or data.
            spec = importlib.util.spec_from_file_location('_fast04_joint', ROOT / 'medharness/__init__.py',
                    submodule_search_locations=[str(private), str(ROOT / 'medharness')])
            package = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = package
            spec.loader.exec_module(package)
            cls.factory = importlib.import_module('_fast04_joint.pipeline').Harness
        cls.pairs = [(f'Fiction{i}', f'Fiction{i}') for i in range(4)]
        make_index(cls.root / 'index', cls.pairs)

    def run_case(self, mode, fault=None):
        out = self.root / self._testMethodName
        fake = FakeFast(mode, fault)
        cfg = fixture_cfg(self.root / 'index', mode)
        result = execute(cfg, self.pairs, out, limits(workers=4, qwen=4, verifier=2), fake, factory=self.factory)
        self.assertEqual(result, replay(out))
        self.assertIsNone(result['within_60s'])
        self.assertEqual(result['models'][QWEN]['peak'], 4)
        return out, fake, result

    def check_routing(self, mode):
        out, fake, result = self.run_case(mode)
        self.assertEqual(result['valid'], 4, (out / 'errors.jsonl').read_text())
        self.assertTrue(result['clean'])
        self.assertEqual(result['models'][GPT]['attempts'], 0 if mode == 'qwen' else 8)
        self.assertEqual(result['models'][QWEN]['attempts'], 24 if mode == 'qwen' else 16)
        self.assertEqual(sum(x['completion'] for x in result['models'].values()), 84)
        self.assertEqual(sum(x['prompt'] for x in result['models'].values()), 2844)
        self.assertGreaterEqual(result['submit_to_delivery']['p95_s'], result['latency']['p95_s'])
        tickets = {t.key: t for t in fake.calls}
        answers = [json.loads(x) for x in (out / 'answers.jsonl').read_text().splitlines()]
        for i, (qid, _) in enumerate(self.pairs):
            trace = json.loads((out / 'traces' / f'{qid}.json').read_bytes())
            self.assertEqual(trace['events'][-1]['aliases'], {'S1': f'{401+i}#a0'})
            self.assertEqual(trace['spans'][f'{401+i}#a0']['text'], source(qid))
            self.assertEqual(answers[i]['metadata']['info_need_id'], qid)
            self.assertEqual(answers[i]['references'][0]['ref_excerpt'], source(qid))
            self.assertEqual(answers[i]['references'][0]['record_id'], f'PMID: {401+i}')
            for e in trace['events']:
                if u := e.get('usage'):
                    t = tickets.pop(u['ticket'])
                    self.assertEqual((t.qid, t.tag, t.request_sha256), (qid, e['stage'], e['attempt']['request_sha256']))
                    self.assertEqual((u['prompt'], u['completion']), (100 + 10 * i + t.ordinal, t.ordinal))
        self.assertFalse(tickets)

    def test_qwen_only(self):
        self.check_routing('qwen')

    def test_gpt_admission(self):
        self.check_routing('gpt')

    def test_seventh_call_reuses_no_alias_or_ticket(self):
        out, fake, r = self.run_case('gpt', 'supplement')
        self.assertEqual(r['valid'], 4, (out / 'errors.jsonl').read_text())
        self.assertEqual(len(fake.calls), 28)
        self.assertEqual(r['models'][GPT]['attempts'], 8)
        for i, (qid, _) in enumerate(self.pairs):
            trace = json.loads((out / 'traces' / f'{qid}.json').read_bytes())
            self.assertEqual(trace['events'][-1]['aliases'], {'S1': f'{401+i}#a0', 'S2': f'{801+i}#a0'})
            self.assertEqual(len({e['usage']['ticket'] for e in trace['events'] if e.get('usage')}), 7)

    def test_wrong_local_receipt_isolated(self):
        out, fake, r = self.run_case('gpt', 'foreign')
        self.assertEqual(r['valid'], 3)
        self.assertFalse(r['clean'])
        self.assertEqual(json.loads((out / 'errors.jsonl').read_bytes())['error'], 'wrong_ticket')
        self.assertEqual(len(fake.calls), 23)

    def test_no_hidden_retry_or_credit_for_incomplete_batch(self):
        out, fake, r = self.run_case('qwen', 'length')
        self.assertEqual(len(fake.calls), 24)
        self.assertEqual(r['incomplete_questions'], 1)
        self.assertFalse(r['clean'])
        self.assertEqual(r['models'][QWEN]['success'], 23)
        # The original fast path may still deliver a fully reviewed atomic alternative.
        self.assertEqual(r['valid'], 4)

    def test_scientific_abstention_blocks_admission_even_when_all_calls_succeed(self):
        out, _, r = self.run_case('qwen', 'reject')
        self.assertEqual((r['valid'], r['models'][QWEN]['success']), (3, 24))
        def read(name):
            return [json.loads(x) for x in (out / name).read_text().splitlines()]
        meta = dict(read('batch.json')[0], external_start=True, mode='local_pair')
        gate = summarize(meta, read('questions.jsonl'), read('requests.jsonl'))
        self.assertIs(gate['within_60s'], False)
        self.assertEqual(gate['amortized_s'], r['batch_wall_s'] / 3)


if __name__ == '__main__':
    unittest.main()
