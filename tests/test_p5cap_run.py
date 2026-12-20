import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from scripts import p5cap_run as run
from scripts.p5cap_delivery import build, check_packet
from scripts.p5s_packets import item
import random


class CapRun(unittest.TestCase):
    def test_budget(self):
        for n, expected in [(30720, 1), (30721, 0)]:
            tok = SimpleNamespace(apply_chat_template=lambda *a, **kw: range(n))
            with patch.object(run, 'save'), patch.object(run, 'request') as req:
                budget = run.Budget('write', tok)
                budget('write', run.RUN/'write', 'B+', 'x', {}, {})
                self.assertEqual(req.call_count, expected)
                if expected:
                    budget.count = 16
                    with self.assertRaises(ValueError):
                        budget('write', run.RUN/'write', 'C', 'x', {}, {})

    def test_reuse_and_mock(self):
        cfg = run.plan()
        self.assertEqual(sum(len(r['reuse']) for r in cfg['rows']), 42)
        self.assertEqual(sum(len(r['fresh']) for r in cfg['rows']), 12)
        with tempfile.TemporaryDirectory(dir=run.CAP) as temp, patch.object(run, 'RUN', Path(temp)), \
                patch('scripts.p5cap_delivery.RUN', Path(temp)):
            calls = []
            def fake(mode, folder, tag, system, data, schema):
                calls.append(tag)
                if tag in ('B+', 'C'):
                    return dict(sentences=[dict(text='Test.', source_ids=['S1'])])
                if tag == 'coverage':
                    return dict(action='insert', position=2, issue='test')
                if tag == 'patch':
                    return dict(text='Second.', source_ids=['S1'])
                return None
            old = run.old_decisions()
            for r in cfg['rows']:
                if r['fresh']:
                    i = r['index']
                    run.write(i, fake)
                    run.check(i, old[i], fake)
            self.assertEqual(calls.count('patch'), 4)
            questions, exports, metadata, _ = build(cfg)
            self.assertEqual(len(exports), 108)
            self.assertEqual(sum(m['reused_writer'] for m in metadata), 84)
            for q, (pairs, src) in questions.items():
                packet, _ = item(q, pairs, src, random.Random(1))
                check_packet(packet)
