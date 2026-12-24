"""Synthetic cases for the offline prefix auditor. No real questions, index, or service."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from medharness import export
from scripts import fast_prefix04 as f


def fixture(context=(), repeated=False, unsafe=False):
    text = 'Synthetic observation showed a decrease in symptoms.'
    qid, question = 'Q', 'Synthetic symptoms'
    trace = dict(qid=qid, question=question, rounds=[dict(tag='initial', queries=[question])],
                 docs={'401': dict(key='401', pmid='401', title=question, abstract=text, year=2010,
                                   rounds={'0': 1}, passages={})})
    obs = dict(facet='F1', outcome='symptoms', comparison='example', result=['S1'] * (2 if repeated else 1),
               context=list(context), text=text)
    values = dict(plan=dict(facets=[question], queries=[question], min_year=None), screen=dict(reports=['D1']),
                  read=dict(observations=[obs], search=[]), write=dict(sentences=[dict(uses=['U1'], text=text)]),
                  local=dict(D1='ok'), whole=dict(decisions=dict(W1='keep'), residual='unsafe' if unsafe else 'safe'))
    rows = []

    def fake(stage, raw):
        n = len(rows) + 1
        reply = dict(prompt=100, completion=10, finish='stop', value=values[stage])
        rows.append(dict(reply, ticket=f'fixture-{n}', qid=qid, model=f.QWEN, tag='fast_' + stage,
                         raw=raw, request_sha256=f.digest(raw), value_sha256=f.digest(f.encode(values[stage]).encode()),
                         ordinal=n, replayable=True, dispatched=True))
        return reply

    s = f.fast_core.run(f.RecordedRetrieval(trace, 'reject'), qid, question, backend=fake)
    for row, e in zip(rows, [e for e in s.events if e.get('usage')], strict=True):
        e['usage']['ticket'] = row['ticket']
    trace = s.to_json()
    final = dict(qid=qid, state_known=True, unknown_usage=0, status=s.events[-1]['status'], attempts=len(rows),
                 public_tickets=[r['ticket'] for r in rows], known_prompt=len(rows) * 100, known_completion=len(rows) * 10)
    record = export.render(s, 't', 's') if s.answer else export.empty_row(qid, question, 't', 's')
    return trace, rows, final, (f.encode(record) + '\n').encode()


class Differential(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate, _ = f.sources()

    def test_identical_delivery_and_identical_abstention(self):
        for unsafe in (False, True):
            trace, rows, final, line = fixture(unsafe=unsafe)
            f.bind(trace, rows, final)
            plan, wire = f.compare(self.candidate, trace, rows, line)
            self.assertEqual(len(plan['prefix']), 6)
            self.assertTrue(plan['full_reuse'])
            self.assertEqual(plan['baseline_status'], 'unsafe_residual' if unsafe else 'delivered')
            self.assertEqual(plan['identical_export_line_sha256'], f.digest(line))
            self.assertIsNone(wire)

    def test_overlap_adds_first_writer_but_not_an_answer(self):
        trace, rows, final, line = fixture(['S1'])
        f.bind(trace, rows, final)
        plan, wire = f.compare(self.candidate, trace, rows, line)
        self.assertEqual([s['stage'] for s in plan['prefix']], ['plan', 'screen', 'read'])
        self.assertEqual(plan['normalized'], [[1]])
        self.assertEqual(plan['branch']['new_cards'], 1)
        self.assertIsNone(wire['previous_raw'])
        self.assertEqual(f.digest(wire['next_raw']), plan['branch']['next_sha256'])
        self.assertIsNone(plan['identical_export_line_sha256'])

    def test_repeat_inside_result_is_not_repaired(self):
        trace, rows, _, line = fixture(['S1'], repeated=True)
        plan, wire = f.compare(self.candidate, trace, rows, line)
        self.assertTrue(plan['full_reuse'])
        self.assertEqual(plan['normalized'], [[]])
        self.assertEqual(plan['baseline_status'], 'no_observations')
        self.assertIsNone(wire)

    def test_first_changed_byte_is_terminal_even_if_later_stage_matches(self):
        _, rows, _, _ = fixture()
        prefix = f.Prefix(rows)
        with self.assertRaises(f.Branch):
            prefix('plan', rows[0]['raw'] + b' ')
        self.assertEqual(prefix.used, [])
        with self.assertRaises(f.Unknown):
            prefix('screen', rows[1]['raw'])
        with self.assertRaises(f.Branch):
            f.Prefix(rows)('read', rows[0]['raw'])

    def test_trust_failures_are_not_candidate_forks(self):
        for key, bad in [('qid', 'foreign'), ('ordinal', 99), ('replayable', False), ('dispatched', False),
                         ('request_sha256', 'fake'), ('ticket', 'fixture-3'), ('model', 'different'),
                         ('prompt', 4), ('value', {}), ('raw', b'{}')]:
            with self.subTest(key=key):
                trace, rows, final, _ = fixture()
                rows[0][key] = bad
                with self.assertRaises(f.Unknown):
                    f.bind(trace, rows, final)

    def test_missing_retrieval_export_and_source_drift_are_not_reusable(self):
        trace, rows, _, line = fixture()
        with self.assertRaisesRegex(f.Unknown, 'export_drift'):
            f.compare(self.candidate, trace, rows, line.rstrip())
        trace['rounds'][0]['queries'] = ['different']
        with self.assertRaises(f.Unknown):
            f.compare(self.candidate, trace, rows, line)
        with self.assertRaisesRegex(f.Unknown, 'digest'):
            f.pinned(Path(__file__), '0' * 64)
        trace, rows, _, line = fixture()
        trace['docs']['401']['abstract'] = 'Different evidence.'
        with self.assertRaisesRegex(f.Unknown, 'control_wire'):
            f.compare(self.candidate, trace, rows, line)


if __name__ == '__main__':
    unittest.main()
