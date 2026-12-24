"""Mock responses exercise the actual Fast pipeline. They test boundaries, not model behavior."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from medharness import cli, export, fast_core as core
from test_fast_core import REPORTS
from test_fast_reader_overlap import candidate as baseline, overlap, stage
from test_fast_whole import B, P, Q, Keyed, gap, harness, veto


def run_trial(backend, *, mode='excerpts_first', abstract=None):
    h=harness()
    h.cfg['fast']=cli.load_config(Path(__file__).resolve().parents[1]/'configs/fast_v4.toml')['fast']
    h.cfg['fast']['writer']=mode
    if abstract:
        reports=deepcopy(REPORTS)
        reports[0]['abstract']='Adults received Quartz or Copper.\n'+abstract
        h.pubmed.search.side_effect=lambda *_: reports
    return h.run('fixture', Q, fast_backend=backend)


def draft(text, *uses):
    return lambda _:dict(sentences=[dict(text=text,uses=list(uses))])


def summary(text):
    def change(v):
        v['observations'][0]['text']=text
        return v
    return change


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(',',':')).encode()


class WriterV4(unittest.TestCase):
    def test_sole_wire_difference_and_explicit_disable(self):
        for query in (None, gap()):
            a,b,c = [Keyed(gap=query,edits={'read':overlap},maximum=True) for _ in range(3)]
            control=baseline(a)
            off=run_trial(b,mode='original')
            new=run_trial(c)
            self.assertEqual(a.wires,b.wires)
            self.assertEqual(list(a.wires),list(c.wires))
            self.assertEqual([k for k in a.wires if a.wires[k]!=c.wires[k]], ['write'])
            candidate=json.loads(c.wires['write'])
            self.assertTrue(candidate['messages'][0]['content'].endswith(core.WRITE))
            candidate['messages'][0]['content']=core.WRITE
            self.assertEqual(encode(candidate),a.wires['write'])
            self.assertEqual(off.answer,control.answer)
            self.assertEqual(export.render(new,'t','e'),export.render(control,'t','e'))
            self.assertEqual(new.events[-1]['reserved'],3584 if query else 2944)

    def test_full_lines_survive_a_lossy_summary(self):
        result='Valve failure was 12% on Quartz versus 20% on Copper, a reported 40% relative reduction.'
        lead='Failure was 20% on Copper.'
        b=Keyed(edits=dict(read=summary(lead),write=draft(result,'U1')))
        s=run_trial(b,abstract=result)
        packet=b.packet('write')
        self.assertEqual(packet['observations'][0]['text'],lead)
        self.assertEqual(packet['sources']['S2']['text'],result)
        self.assertEqual(b.packet('whole')['answer']['W1']['links'],[dict(result=['S2'],context=['S1'])])
        self.assertEqual(s.answer,[dict(text=result,spans=['11#a1','11#a0'])])
        self.assertEqual(export.verbatim_issues(s),[])

    def test_summary_omission_can_still_pass(self):
        short='Copper had a failure rate of 20%.'
        b=Keyed(edits=dict(read=summary(short),write=draft(short,'U1')))
        s=run_trial(b)
        self.assertEqual(s.answer[0]['text'],short)
        self.assertIn('12%',b.packet('write')['sources']['S2']['text'])
        self.assertNotIn('12%',s.answer[0]['text'])

    def test_unbound_time_not_added_by_static_or_fallback(self):
        unbound='After 831 weeks, failure was lower on Quartz.'
        b=Keyed(edits=dict(read=summary(unbound),write=draft(unbound,'U1')))
        s=run_trial(b)
        self.assertEqual(stage(s,'static')['flags'],{'D1':['unlocated_number'],'U1':['unlocated_number']})
        self.assertEqual(s.events[-1]['status'],'static_empty')
        self.assertNotIn('local',b.calls)

    def test_each_atom_still_needs_a_vote_and_whole_sees_actual_subset(self):
        b=Keyed(edits=dict(write=draft('After 831 weeks, the trials agreed.','U1','U2'),
                           local=veto('U1')))
        s=run_trial(b)
        self.assertEqual(s.answer,[dict(text=B,spans=['22#a0'])])
        self.assertEqual(stage(s,'whole_check')['origin'],{'W1':'U2'})
        self.assertEqual(list(b.packet('whole')['sources']),['S3'])

    def test_one_report_can_support_a_pooled_result(self):
        b=Keyed(edits=dict(write=draft(P,'U3')))
        s=run_trial(b)
        self.assertEqual(s.answer,[dict(text=P,spans=['33#a0'])])
        self.assertEqual(len(export.render(s,'t','e')['references']),1)

    def test_semantic_false_approvals_remain_possible(self):
        for unsupported in ('Failure was 20% on Quartz versus 12% on Copper.',
                            'No valve failures occurred in either arm.',
                            'The studies established equivalent survival in children.',
                            'The absolute difference in failure was 40%.'):
            with self.subTest(unsupported=unsupported):
                source='Failure was 12% on Quartz versus 20% on Copper with a 40% relative reduction.'
                def attempt(local):
                    b=Keyed(edits=dict(write=draft(unsupported,'U1','U2'),local=local))
                    return run_trial(b,abstract=source)
                self.assertEqual(attempt(lambda v:v).answer[0]['text'],unsupported)
                self.assertFalse(attempt(veto('D1','U1','U2')).answer)

    def test_unrecorded_and_zero_are_not_interchangeable(self):
        source='No seal failures occurred, but wear was not measured.'
        b=Keyed(edits=dict(write=draft('Neither failures nor wear occurred.','U1'),
                           local=veto('D1','U1')))
        self.assertFalse(run_trial(b,abstract=source).answer)

    def test_no_claim_acceptance_on_bad_messages_or_unsafe_residual(self):
        for b,status in [
            (Keyed(length='local'),'invalid_local'),(Keyed(length='whole'),'invalid_whole'),
            (Keyed(dict(decisions={'W1':'keep','W2':'unsupported'},residual='unsafe')),'unsafe_residual'),
            (Keyed(dict(decisions={'W1':'keep'},residual='safe')),'invalid_whole')]:
            s=run_trial(b)
            self.assertFalse(s.answer)
            self.assertEqual(s.events[-1]['status'],status)
        bad=Keyed(length='write',edits={'local':veto('D1','D2','D3')})
        self.assertEqual(run_trial(bad).events[-1]['status'],'local_empty')
        self.assertNotIn('whole',bad.calls)

    def test_overlong_context_no_retry(self):
        h=harness()
        h.cfg['fast'].update(reader_overlap='result_first',writer='excerpts_first')
        s=core.State('fixture','z'*32768)
        b=Keyed()
        with self.assertRaisesRegex(core.Stop,'write_context_bound'):
            core._compose(s,core.Budget(h,s,b),{'U1':dict(id='U1')},{})
        self.assertFalse(b.calls)

    def test_bad_config_before_request(self):
        for writer,reader in [('other','result_first'),('excerpts_first','reject')]:
            h,b=harness(),Keyed()
            h.cfg['fast'].update(reader_overlap=reader,writer=writer)
            with self.assertRaises(ValueError):
                h.run('fixture', Q, fast_backend=b)
            self.assertFalse(b.calls)


if __name__=='__main__':
    unittest.main()
