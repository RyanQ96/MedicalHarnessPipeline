"""Coordinator's public, read-only packet parser plus synthetic malformed examples."""
import random
import runpy
import unittest
from scripts.p5s_panel import ARCHIVE
from scripts.p5s_packets import visible, item, audit


class Packets(unittest.TestCase):
    def test_interface(self):
        check = runpy.run_path(str(ARCHIVE / 'scripts/p5_blind.py'))['visible']
        src = {'S8': dict(text='Observation.', record_id='Example', title='Title', year=2000)}
        ok = [dict(text='Statement.', source_ids=['S8'])]
        view = visible(ok, src)
        self.assertEqual(view['sentences'][0]['source_ids'], ['E1'])
        check(dict(answer_id='x', **view))
        for ids in ([], ['S8', 'S9'], ['S8', 'S8'], ['S9']):
            invalid = [dict(text='Other.', source_ids=ids)]
            with self.assertRaises(ValueError):
                check(dict(answer_id='x', sentences=invalid, sources=src))
            self.assertEqual(visible(ok + invalid, src), visible([], src))
            check(dict(answer_id='x', **visible(ok + invalid, src)))
        pairs = {'A': ok, 'B': ok, 'C': invalid, 'D': []}
        packet, key = item('Question?', pairs, src, random.Random(10))
        self.assertEqual(len(packet['answers']), 2)
        self.assertEqual(key['arms']['C'], key['arms']['D'])
        audit([packet], [key], {'Question?': (pairs, src)})
        for answer in packet['answers']:
            check(answer)
