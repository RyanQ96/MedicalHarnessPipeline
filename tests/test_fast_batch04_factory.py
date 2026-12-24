"""Offline factory and transport parity. Only the index and the last hop are fake."""
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from medharness import fast_core, pipeline
from scripts.batch04 import runner
from scripts.batch04.dispatch import LocalPair, QWEN, Receipt, encode
from test_fast_batch04_core import fixture_cfg


class FactoryTests(unittest.TestCase):
    def test_identity(self):
        from scripts.batch04.runtime import pipeline as legacy
        self.assertIs(runner.Harness, legacy.Harness)
        self.assertIs(runner.LLM, legacy.LLM)
        self.assertIsNot(runner.LLM, pipeline.LLM)
        self.assertEqual(runner._resolve_factory(runner._DEFAULT, None), (legacy.Harness, True))
        self.assertEqual(runner._resolve_factory(runner._DEFAULT, 'qwen'), (pipeline.Harness, True))
        self.assertEqual(runner._resolve_factory(legacy.Harness, 'qwen'), (legacy.Harness, True))
        for factory in (pipeline.Harness, type('Custom', (legacy.Harness,), {})):
            self.assertEqual(runner._resolve_factory(factory, 'qwen'), (factory, False))

    def test_fast_dispatch_and_meter(self):
        from scripts.batch04.runtime import pipeline as legacy
        cfg = fixture_cfg(Path('unused'), 'qwen')
        cfg['fast'].update(whole='keyed', reader_overlap='result_first')
        text = 'Red crates are in inventory.'
        stock = Mock()
        stock.search.return_value = [dict(pmid='101', title='Crates', abstract=text, year=2019)]
        replies = dict(plan=dict(queries=['crates'], facets=['stock'], min_year=None), screen=dict(reports=['D1']),
                       read=dict(observations=[dict(facet='F1', outcome='stock', comparison='crates',
                                 result=['S1'], context=[], text=text)], search=[]),
                       write=dict(sentences=[dict(uses=['U1'], text=text)]), local={'D1': 'ok'},
                       whole=dict(decisions={'W1': 'keep'}, residual='safe'))

        def run(*, cold=False, lost=False, **kwargs):
            wires = {}

            def send(ticket, raw):
                tag = ticket.tag.removeprefix('fast_')
                self.assertNotIn(tag, wires)
                wires[tag] = raw
                message = dict(role='assistant', content=encode(replies[tag]))
                reply = dict(model=QWEN, choices=[dict(message=message, finish_reason='stop')])
                if not (lost and tag == 'read'):
                    reply['usage'] = dict(prompt_tokens=80, completion_tokens=7)
                return Receipt(ticket, 200, encode(reply).encode())

            with tempfile.TemporaryDirectory() as tmp, patch.object(LocalPair, '__call__', side_effect=send):
                out = Path(tmp) / 'batch'
                start = time.monotonic()
                result = runner.execute(cfg, [('stock', 'Where are the crates?')], out, runner.limits(),
                                        LocalPair(cfg, lambda: None), runner_start=start, origin=start - int(cold),
                                        external_start=cold, **kwargs)
                self.assertEqual(result['external_cold_start_s'], 1 if cold else None)
                self.assertEqual(result['models'][QWEN]['unknown_usage'], int(lost))
                self.assertEqual(result['valid'], int(not lost), (list(wires), (out / 'errors.jsonl').read_text()))
                self.assertEqual(list(wires), list(replies)[:3] if lost else list(replies))
                self.assertEqual(result['models'][QWEN]['dispatched'], len(wires))
                if result['mode'] == 'synthetic' or not cold:
                    self.assertIsNone(result['within_60s'])
                elif lost:
                    self.assertIs(result['within_60s'], False)
                return result['mode'], wires, (out / 'answers.jsonl').read_bytes()

        with patch.object(pipeline.index, 'pubmed', return_value=stock), patch.object(legacy.index, 'pubmed', return_value=stock), \
             patch.object(pipeline.LLM, 'chat', side_effect=AssertionError) as chat, \
             patch.object(fast_core.full_writer, '_local', side_effect=AssertionError) as direct, \
             patch.object(fast_core, 'run', wraps=fast_core.run) as core:
            original = run(factory=legacy.Harness)
            core.assert_not_called()
            self.assertEqual(original[0], 'local_pair')
            self.assertEqual(run(cold=True), original)
            self.assertIsNone(core.call_args.args[0].llm)
            self.assertEqual(run(factory=pipeline.Harness, cold=True), ('synthetic', *original[1:]))
            self.assertEqual(run(cold=True, lost=True), run(factory=legacy.Harness, cold=True, lost=True))
            chat.assert_not_called()
            direct.assert_not_called()
