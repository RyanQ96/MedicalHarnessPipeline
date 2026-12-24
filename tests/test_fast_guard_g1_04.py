"""Strictly synthetic G1 cases. No real questions, receipts or inference backend."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import fast_guard_g1_04 as pf


def control_fixture():
    qid = 'synthetic'
    text = 'How did symptoms and duration compare?'
    docs = {k: dict(key=k, pmid=k, pmcid=None, title='Report ' + k, year=2020, authors=[],
                    abstract='Symptoms improved. Duration decreased.', passages={}, rounds={'0': 1.0})
            for k in ('301', '302')}
    trace = dict(qid=qid, question=text, rounds=[dict(queries=[text], tag='initial')], docs=docs,
                 events=[dict(stage='retrieve', round=0, queries=[text], tag='initial', seconds=0, usage=None)])
    observations = [dict(facet='F1', outcome='duration' if i % 2 == 0 else 'symptoms', comparison='study arms',
                         result=[f'S{i}'], context=[], text='Duration decreased.' if i % 2 == 0 else 'Symptoms improved.')
                    for i in range(1, 5)]
    reply = dict(plan=dict(queries=[text], facets=['symptoms and duration'], min_year=None),
                 screen=dict(reports=['D1', 'D2']), read=dict(observations=observations, search=[]),
                 write=dict(sentences=[dict(text=o['text'], uses=[f'U{i}']) for i, o in enumerate(observations[:2], 1)]),
                 local=dict(D1='ok', D2='ok'), whole=dict(decisions=dict(W1='keep', W2='keep'), residual='safe'))

    def original(tag, raw):
        return dict(value=reply[tag], prompt=100, completion=20, finish='stop')
    s = pf.fast_core.run(pf.control.Retrieval(trace), qid, text, backend=original)
    assert pf.control.eligibility(s) == (True, 'safe_with_space')
    row = pf.control.render(s, pf.encode(dict(metadata=dict(team_id='unit', submission_id='test'))).encode())
    return pf.control.Snapshot(s, row, True, 'safe_with_space', pf.digest(row))


def addition():
    return dict(question_quote='symptoms and duration',
                text='Both reports found improved symptoms and shorter duration.',
                outcomes=[dict(outcome='symptoms', units=['U1', 'U3']), dict(outcome='duration', units=['U2', 'U4'])])


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g, cls.hashes = pf.sources()

    def setUp(self):
        self.x = control_fixture()
        self.initial = pf.pin(vars(self.x.state))
        self.raw = pf.capture(self.g, self.x)
        self.bundle = pf.Bundle({}, pf.control.Bundle({}, {'synthetic': self.x}), self.g, {'synthetic': self.raw})

    def apply(self, change=None):
        calls = []
        responses = dict(g1_propose=dict(additions=[addition()]), g1_local=deepcopy(self.g.PASS),
                         g1_whole=dict(decisions=dict(W1='keep', W2='keep', W3='keep'), residual='safe'))
        if change:
            change(responses)

        def fake(stage, raw):
            calls.append(stage)
            self.assertEqual(json.loads(raw)['max_tokens'], pf.CAPS[stage])
            if stage == 'g1_propose':
                self.assertEqual(raw, self.raw)
            return dict(prompt=70, completion=15, finish='stop', value=responses[stage])
        s = self.g.apply(pf.harness(), self.bundle.restore('synthetic').state, backend=fake)
        self.assertEqual(pf.pin(vars(self.x.state)), self.initial)
        return s, pf.control.render(s, self.x.row), calls

    def test_whole_packet_only_and_pinned_control(self):
        self.assertEqual(self.hashes['control'], pf.CONTROL)
        self.assertIs(self.g.core.State, pf.pipeline.State)
        self.assertEqual(self.raw, pf.proposal_wire(self.g, pf.visible(self.x.state, ['U1', 'U2', 'U3', 'U4'])))
        self.assertEqual(self.initial, pf.pin(vars(self.x.state)))
        with self.assertRaises(pf.Unknown):
            self.bundle.proposal('other')

    def test_four_whole_units_and_two_sided_approval(self):
        s, row, calls = self.apply()
        self.assertEqual(calls, list(pf.CAPS))
        self.assertEqual(s.events[-1]['status'], 'appended', s.events[-1])
        self.assertEqual(s.answer[:-1], self.x.state.answer)
        self.assertEqual(s.answer[-1]['spans'], ['301#a0', '302#a0', '301#a1', '302#a1'])
        self.assertTrue(self.bundle.verify('synthetic', s, row, links=['U1', 'U3', 'U2', 'U4'])['ok'])
        with self.assertRaisesRegex(pf.Unknown, 'supplied_links'):
            self.bundle.verify('synthetic', s, row, links=['U1', 'U2', 'U3', 'U4'])

    def test_outcome_groups_independent_vetoes(self):
        for groups in [[['U1', 'U3'], ['U2']], [['U1', 'U2']], [['U1'], ['U2']],
                       [['U1', 'U3'], ['U1', 'U4']], [['U1', 'U3'], ['U2', 'U4', 'U1']],
                       [['U1', 'U3'], ['U2', 'unknown']]]:
            outcomes = [dict(outcome=f'o{i}', units=group) for i, group in enumerate(groups)]
            with self.assertRaises(pf.Unknown):
                pf.outcome_links(self.x.state, outcomes, ['U1', 'U2', 'U3', 'U4'])
        # Reuse the same physical result through two distinct card IDs.
        s = deepcopy(self.x.state)
        pf.event(s, 'fast_summary')['cards'][1]['result'] = ['S1']
        with self.assertRaisesRegex(pf.Unknown, 'duplicate_report_or_result'):
            pf.outcome_links(s, addition()['outcomes'], ['U1', 'U2', 'U3', 'U4'])

    def test_abstention_local_or_whole_veto_preserves_exact_line(self):
        for count, change in [(1, lambda r: r['g1_propose'].update(additions=[])),
                              (2, lambda r: r['g1_local'].update(sides='missing')),
                              (2, lambda r: r['g1_local'].update(gap='modifier')),
                              (3, lambda r: r['g1_whole']['decisions'].update(W1='uncertain')),
                              (3, lambda r: r['g1_whole']['decisions'].update(W3='unsupported')),
                              (3, lambda r: r['g1_whole'].update(residual='unsafe'))]:
            s, row, calls = self.apply(change)
            self.assertEqual(len(calls), count)
            self.assertEqual(row, self.x.row)
            self.assertEqual(self.bundle.verify('synthetic', s, row)['action'], 'unchanged')

    def test_forged_or_missing_receipt_cannot_approve_append(self):
        good, row, _ = self.apply()
        for tamper in (lambda s: s.events[-2]['result']['decisions'].update(W1='uncertain'),
                       lambda s: s.events[-3]['result'].update(balance='selective'),
                       lambda s: s.events[-4]['result']['additions'][0]['outcomes'][1].update(units=['U2']),
                       lambda s: s.events[-3]['attempt'].update(request_sha256='wrong'),
                       lambda s: s.events[-2]['usage'].update(finish='length'),
                       lambda s: s.events.pop(-3), lambda s: s.events[-1].update(failed=True),
                       lambda s: s.answer[0].update(text='Revised old answer.'),
                       lambda s: s.answer[-1].update(spans=['301#a0'])):
            s = deepcopy(good)
            tamper(s)
            outcome, returned = self.bundle.review('synthetic', s, row)
            self.assertFalse(outcome['ok'])
            self.assertEqual(returned, self.x.row)

    def test_transport_error_fails_without_retry(self):
        calls = []
        def fail(tag, raw):
            calls.append(tag)
            raise TimeoutError('synthetic')
        s = self.g.apply(pf.harness(), self.x.state, backend=fail)
        self.assertTrue(s.events[-1]['failed'])
        self.assertEqual(calls, ['g1_propose'])
        outcome, row = self.bundle.review('synthetic', s, self.x.row)
        self.assertEqual(outcome['action'], 'rollback')
        self.assertEqual(row, self.x.row)


if __name__ == '__main__':
    unittest.main()
