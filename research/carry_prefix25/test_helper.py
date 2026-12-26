"""Only invented warehouse records. Run directly from the worktree root under python3 -IBS."""
import sys


def _isolate():
    def guard(event, args):
        if (event.startswith(('socket.', 'subprocess.', 'os.exec', 'os.spawn', 'os.posix_spawn'))
                or event in ('os.system', 'os.fork')
                or (event == 'import' and args[0].split('.')[0] in
                    {'_socket', 'socket', 'subprocess', '_posixsubprocess', 'torch'})):
            raise RuntimeError('forbidden operation: ' + event)

    sys.addaudithook(guard)
    from types import ModuleType

    # Only unused import-time dependencies. Any attempt to call these fails.
    for name, attrs in [('http.client', ['HTTPConnection', 'HTTPException']),
                        ('medharness.llm', ['LLM']), ('tantivy', []),
                        ('concurrent.futures', ['ProcessPoolExecutor', 'ThreadPoolExecutor'])]:
        stub = sys.modules[name] = ModuleType(name)
        for attr in attrs:
            setattr(stub, attr, None)
    sys.path.extend(['.', 'research/carry_prefix25'])


if __name__ == '__main__':
    _isolate()
    import helper
else:
    from research.carry_prefix25 import helper

from copy import deepcopy
from hashlib import sha256
import json
import unittest

from medharness import _writer_contract as p, comparison_completion, export, full_writer
from medharness import study_binding as sb
from medharness.pipeline import Harness, State


def warehouse(key='rack', label='CRATE 41', number='00000017'):
    s = State('inventory', 'How many items were stored by color?')
    registration = f'({label} Study ClinicalTrials.gov number, NCT{number} .).'
    doc = s.docs[key] = dict(key=key, pmid=key, year=2024, title='Warehouse inventory',
                             abstract='Blue had 12 items. Red had 9 items. Green had 5 items. '
                                      + registration)
    lines = Harness.spans_of(None, doc)
    s.spans = {sp['id']: sp for sp in lines}
    s.evidence = list(s.spans)
    title, blue, red, green, identity = s.evidence
    findings = [dict(text=lines[i]['text'], result=[i+1], context=[]) for i in (1, 2, 3)]
    node = sb._registration_hint(lines, sb.graph(lines, dict(findings=findings)))
    s.answer = [dict(text=lines[2]['text'], spans=[red, title]),
                dict(text=lines[1]['text'], spans=[blue]),
                dict(text=lines[3]['text'], spans=[green]),
                dict(text=f'In {label}, blue had 12 items.', spans=[blue, identity])]
    s.events = [
        dict(stage='report_read', key=key, sources=list(s.evidence), error=None),
        dict(node, stage='study_map', error=None),
        dict(stage='study_check', key=key, candidate=deepcopy(s.answer[1]), result_ids=[blue],
             accepted=True, repair=False, error=None, flags=[], response=dict(supported=True)),
        dict(stage='scope_pool'),
    ]
    return s


def prefix():
    state = warehouse()
    first = deepcopy(state.answer[:3])
    candidate = deepcopy(first)
    candidate[1]['text'] = 'Blue had 12 items in CRATE 41.'
    return dict(state=state, uses=[['U1'], ['U2'], ['U3']], first_draft=first, candidate=candidate,
                question_conditioned=True)


def wires(state, first_draft, candidate, **unused):
    # Independent control. Position 2 fails static number provenance until the carry.
    data, aliases, _ = full_writer.project(state)
    ids = {sid: a for a, sid in aliases.items()}
    sources = data['sources']
    rows = [dict(text=r['text'], source_ids=[ids[x] for x in r['spans']]) for r in first_draft]
    w1 = p.wire('write', p.WRITE, data, p.schema(data, 'B'))
    w2 = p.wire('write', *comparison_completion.request(state.question, sources, rows, explicit=True))

    def case(i, extra=()):
        r = candidate[i-1]
        return dict(index=i, text=r['text'],
                    excerpts={ids[x]: sources[ids[x]] for x in [*r['spans'], *extra]})

    cases = [case(1), case(2, ['rack#a3']), case(3)]
    control = p.wire('local', p.ATOM, dict(cases=[case(3), case(1)]), p.LOCAL)
    local = p.wire('local', p.ATOM, dict(cases=cases[::-1]), p.LOCAL)
    whole = p.wire('whole', p.WHOLE, dict(question=state.question, answer=cases), p.GLOBAL)
    return w1, w2, control, local, whole


def digest(raw):
    return sha256(raw).hexdigest()


W1 = '3ec7004f5b7ddfd10fdfb34e35ebd8b7a694f328e57aa3e696288c399d4382ca'
W2 = '2ba47904a946043a626a8177f09db02db1a39d560ae4dd8ff3160239d617815b'
OLD = '2f1c939ae28d79bb9ce2383d357cf27e43989b7c00564bfc0f24ed5ea5e1e810'
LOCAL = '833c3ef9e211a06dc0ff1333cdf13b7f3d2206ec177b3f046c927b2124ac2a2d'
WHOLE = '594644efaa7888a86ad2e4ec775a9872c0b67b140f883c5e6430cd32cc15405e'
CLOSURE = 'a0d1225c6b289e8bcb2725d8b33fd6f762798485ba7c411739ea6b3c43e4bfc6'


def votes(*keep):
    return dict(sentences=[dict(index=i, supported=i in keep, defect='') for i in (1, 2, 3)])


def whole(*reject, safe=True):
    return dict(reject=list(reject), residual_safe=safe, defect='')


def seal(plan):
    return {k: plan[k] for k in ('treatment_sha256', 'closure_sha256')}


class Measurement(unittest.TestCase):
    def setUp(self):
        self.kw = dict(prefix(), w1_sha256=W1, w2_sha256=W2, old_local_sha256=OLD)
        self.snapshot = deepcopy(self.kw)
        self.calls = []
        self.replies = dict(local=votes(1, 2, 3), whole=whole())

    def send(self, tag, raw):
        self.calls.append((tag, raw))
        return self.replies[tag]

    def measure(self):
        plan = helper.prepare(**self.kw)
        return helper.run(**self.kw, **seal(plan), transport=self.send)

    def test_control_and_treatment_bytes(self):
        expected = wires(**self.kw)
        self.assertEqual(list(map(digest, expected)), [W1, W2, OLD, LOCAL, WHOLE])
        plan = helper.prepare(**self.kw)
        self.assertEqual(plan['control_positions'], [3, 1])
        self.assertEqual(plan['treatment_positions'], [3, 2, 1])
        self.assertEqual(plan['delta'], [dict(position=2, original=['rack#a0'], added='rack#a3')])
        self.assertEqual(plan['treatment_sha256'], LOCAL)
        self.assertEqual(plan['closure_sha256'], CLOSURE)
        self.assertEqual(list(plan['aliases'].values()),
                         ['rack#t', 'rack#a0', 'rack#a1', 'rack#a2', 'rack#a3'])
        out = self.measure()
        self.assertEqual(self.calls, [('local', expected[3]), ('whole', expected[4])])
        self.assertEqual(out['requests'], dict(local=LOCAL, whole=WHOLE))
        self.assertEqual(out['outcome'], 'retained')
        self.assertEqual(out['retained'], [2])
        self.assertEqual(out['final_indices'], [1, 2, 3])
        answer = deepcopy(self.kw['candidate'])
        answer[1]['spans'].append('rack#a3')
        self.assertEqual(out['answer'], answer)
        s = deepcopy(self.kw['state'])
        s.answer = answer
        self.assertEqual(out['evidence'], s.evidence)
        self.assertEqual(out['export'], export.render(s, 'measurement', 'fixed-prefix'))
        self.assertIn(s.spans['rack#a3']['text'], out['export']['references'][0]['ref_excerpt'])
        self.assertFalse(export.verbatim_issues(s) or export.audit([out['export']])['warnings'])
        self.assertNotIn('defect', json.dumps(out))
        out['answer'][0]['spans'].clear()
        self.assertEqual(self.kw, self.snapshot)

    def test_native_veto_with_surviving_positions(self):
        self.replies['local'] = votes(1, 3)
        out = self.measure()
        self.assertEqual((out['outcome'], out['retained'], out['final_indices']), ('veto', [], [1, 3]))
        self.assertEqual(out['answer'], self.kw['candidate'][::2])
        data = json.loads(json.loads(self.calls[1][1])['messages'][1]['content'])
        self.assertEqual([c['index'] for c in data['answer']], [1, 3])
        self.assertNotIn('CRATE', json.dumps(out['export']))
        self.assertEqual(self.kw, self.snapshot)

    def test_native_fallback(self):
        for local, global_vote, count in [(votes(), whole(), 1), (votes(2), whole(2), 2),
                                          (votes(1, 2), whole(safe=False), 2)]:
            self.calls.clear()
            self.replies = dict(local=local, whole=global_vote)
            out = self.measure()
            self.assertEqual(len(self.calls), count)
            self.assertEqual((out['outcome'], out['fallback'], out['retained']), ('fallback', True, []))
            self.assertEqual(out['answer'], self.snapshot['state'].answer)
            self.assertEqual(out['evidence'], self.snapshot['state'].evidence)
            self.assertEqual(self.kw, self.snapshot)

    def test_no_exposure(self):
        self.kw['state'].events[2]['accepted'] = False
        out = self.measure()
        self.assertTrue(out['no_op'])
        self.assertEqual(out['treatment_sha256'], OLD)
        self.assertEqual(out['delta'], [])
        self.assertNotIn('answer', out)
        self.assertFalse(self.calls)
        # A quantity cannot be repaired by the registration line.
        self.kw = deepcopy(self.snapshot)
        self.kw['candidate'][1]['text'] = 'Blue had 41 items.'
        self.assertTrue(self.measure()['no_op'])
        self.assertFalse(self.calls)

    def test_leading_label_and_whole_veto(self):
        self.kw['candidate'][1]['text'] = 'In CRATE 41, blue had 12 items.'
        self.kw['state'].events.pop(2)
        self.replies['whole'] = whole(2)
        out = self.measure()
        self.assertEqual(out['kept'], [1, 2, 3])
        self.assertEqual(out['outcome'], 'veto')
        self.assertEqual(out['final_indices'], [1, 3])
        self.assertEqual(out['retained'], [])
        self.assertFalse(out['fallback'])

    def test_absent_control_is_not_a_no_op(self):
        for row in self.kw['candidate']:
            row['text'] = 'Blue had 41 items.'
        with self.assertRaisesRegex(ValueError, 'no control Local'):
            self.measure()
        self.assertFalse(self.calls)

    def test_changed_identity_evidence_invalidates_w1(self):
        s = self.kw['state']
        old = s.spans['rack#a3']['text']
        new = old.replace('00000017', '00000018')
        s.docs['rack']['abstract'] = s.docs['rack']['abstract'].replace(old, new)
        s.spans['rack#a3']['text'] = new
        s.events[1]['registrations'] = {'NCT00000018': ['rack#a3']}
        with self.assertRaisesRegex(ValueError, 'W1 digest'):
            self.measure()
        self.assertFalse(self.calls)

    def test_export_audit_rejects_placeholder_even_after_admission(self):
        s = self.kw['state']
        # A verbatim but unusable line is enough to trigger the native export audit.
        s.docs['rack']['abstract'] = s.docs['rack']['abstract'].replace('Red had 9 items.', 'TODO\n')
        s.spans['rack#a1']['text'] = 'TODO'
        for rows in (s.answer, self.kw['first_draft'], self.kw['candidate']):
            rows[0] = dict(text='Red items were stored.', spans=['rack#a1'])
        w1, w2, old, *_ = wires(**self.kw)
        self.kw.update(w1_sha256=digest(w1), w2_sha256=digest(w2), old_local_sha256=digest(old))
        self.replies['local'] = votes(1)
        with self.assertRaisesRegex(ValueError, 'invalid export'):
            self.measure()
        self.assertEqual([t for t, _ in self.calls], ['local', 'whole'])

    def test_all_seals_checked_before_calls(self):
        frozen = dict(self.kw, **seal(helper.prepare(**self.kw)))
        for k in ('w1_sha256', 'w2_sha256', 'old_local_sha256', 'treatment_sha256', 'closure_sha256'):
            with self.subTest(k=k), self.assertRaises(ValueError):
                helper.run(**dict(frozen, **{k: '0'*64}), transport=self.send)
        # Reordering old evidence affects fallback but none of the request bytes.
        self.kw['state'].evidence.reverse()
        self.assertEqual(helper.prepare(**self.kw)['treatment_sha256'], LOCAL)
        with self.assertRaisesRegex(ValueError, 'closure'):
            helper.run(**frozen, transport=self.send)
        self.assertFalse(self.calls)

    def test_wrong_source_or_binding(self):
        for change in (
            lambda k: k.update(question_conditioned=False),
            lambda k: k.update(question_conditioned=1),
            lambda k: k.update(state=vars(k['state'])),
            lambda k: k['state'].events.append(dict(stage='full_writer_local')),
            lambda k: k['state'].events.append(dict(stage='full_writer', answer=[])),
            lambda k: k['state'].events[1].update(votes=[]),
            lambda k: k['state'].events[1]['findings'][0]['result'].append('rack#a0'),
            lambda k: k['state'].events[2]['response'].update(reason='private'),
            lambda k: k['state'].docs['rack'].update(rubric=''),
            lambda k: k['state'].spans['rack#a1'].update(text='Blue had 12 items.'),
            lambda k: k['state'].docs['rack'].update(abstract='Stale.'),
            lambda k: k['state'].evidence.append('rack#a1'),
            lambda k: k['uses'][0].append('U1'),
            lambda k: k['uses'].__setitem__(0, 'U1'),
            lambda k: k['uses'].__setitem__(0, ['U88']),
            lambda k: k['first_draft'][0]['spans'].reverse(),
            lambda k: k['first_draft'][0].update(text='A different count.'),
            lambda k: k['candidate'][0].update(rubric=''),
            lambda k: k['candidate'][0].update(text=' '),
            lambda k: k['candidate'][0]['spans'].reverse(),
            lambda k: k['candidate'][1]['spans'].append('rack#a3'),
            lambda k: k['candidate'][1]['spans'].append('rack#a0'),
            lambda k: k['candidate'][0].update(text='A different count.'),
        ):
            self.kw = deepcopy(self.snapshot)
            change(self.kw)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.measure()
        self.assertFalse(self.calls)

    def test_relation_offer_rejected(self):
        s = self.kw['state']
        s.answer = [s.answer[1]]
        s.events.pop()
        for key, label, code in [('bin', 'STACK 32', '00000018'), ('lot', 'TRAY 54', '00000019')]:
            other = warehouse(key, label, code)
            s.docs.update(other.docs)
            s.spans.update(other.spans)
            s.events.extend(other.events[:-1])
            s.evidence.extend(other.evidence)
            s.answer.append(other.answer[1])
        rows = deepcopy(s.answer) + [deepcopy(s.answer[0])]
        rows[-1]['text'] = 'There were 12 blue items.'
        self.kw.update(first_draft=rows, candidate=rows, uses=[['U1'], ['U2'], ['U3'], ['U1']])
        data, _, _ = full_writer.project(s)
        self.kw['w1_sha256'] = digest(p.wire('write', p.WRITE, data, p.schema(data, 'B')))
        with self.assertRaisesRegex(ValueError, 'relation offered'):
            self.measure()
        self.assertFalse(self.calls)

    def test_invalid_response_aborts_even_on_unsafe_residual(self):
        for tag, bad in [('local', [None, {'sentences': []}, dict(votes(1), metadata={}),
                                    votes(1)['sentences'], dict(sentences=votes(1)['sentences'][:2])]),
                         ('whole', [whole(4), whole(2, 2), whole(True), whole(safe=1),
                                    whole(4, safe=False), dict(whole(), defect=None)])]:
            if tag == 'local':
                for update in [dict(index=True), dict(index=2), dict(index=1.0),
                               dict(supported=1), dict(defect=None), dict(extra='')]:
                    reply = votes(1)
                    reply['sentences'][0].update(update)
                    bad.append(reply)
            for reply in bad:
                self.calls.clear()
                self.replies = dict(local=votes(1, 2, 3), whole=whole())
                self.replies[tag] = reply
                with self.subTest(tag=tag, reply=reply), self.assertRaises(ValueError):
                    self.measure()
                self.assertEqual([t for t, _ in self.calls], ['local'] if tag == 'local' else ['local', 'whole'])
        self.assertEqual(self.kw, self.snapshot)

    def test_transport_failure_never_retried(self):
        def fail(tag, raw):
            self.calls.append(tag)
            raise RuntimeError('offline failure')

        with self.assertRaisesRegex(RuntimeError, 'offline failure'):
            helper.run(**self.kw, **seal(helper.prepare(**self.kw)), transport=fail)
        self.assertEqual(self.calls, ['local'])
        self.assertEqual(self.kw, self.snapshot)

    def test_whole_may_only_reject_local_survivors(self):
        self.replies = dict(local=votes(1, 3), whole=whole(2, safe=False))
        with self.assertRaisesRegex(ValueError, 'Whole indices'):
            self.measure()
        self.assertEqual([t for t, _ in self.calls], ['local', 'whole'])


if __name__ == '__main__':
    unittest.main()
