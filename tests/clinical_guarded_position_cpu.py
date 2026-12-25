"""Standalone Linux test. Run with python3 -I -S -B as documented in the design."""
import ctypes
import os
import sys


def isolate():
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise RuntimeError("use -I -S -B")
    os.environ.update(CUDA_VISIBLE_DEVICES="", HIP_VISIBLE_DEVICES="", ROCR_VISIBLE_DEVICES="",
                      NVIDIA_VISIBLE_DEVICES="void", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    # Install before third-party or repository imports. Kill even native calls.
    lib = ctypes.CDLL("/lib64/libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7fff0000))  # ALLOW
    if not ctx:
        raise RuntimeError("seccomp_init")
    for name in ("socket socketpair connect bind listen accept accept4 sendto sendmsg sendmmsg "
                 "clone clone3 fork vfork execve execveat io_uring_setup").split():
        nr = lib.seccomp_syscall_resolve_name(name.encode())
        if nr < 0 or lib.seccomp_rule_add(ctx, ctypes.c_uint32(0x80000000), nr, 0):
            raise RuntimeError(name)
    if lib.seccomp_load(ctx):
        raise RuntimeError("seccomp_load")
    lib.seccomp_release(ctx)

    def guard(event, args):
        if (event.startswith(("socket.", "subprocess.")) or event in ("os.system", "os.exec")
                or event == "import" and args[0].split(".")[0] in {"torch", "cupy", "cuda", "jax"}
                or event == "open" and str(args[0]).startswith(("/dev/nvidia", "/dev/kfd", "/dev/dri"))):
            raise SystemExit("forbidden operation " + event)
    sys.addaudithook(guard)


if __name__ != "__main__":
    raise RuntimeError("standalone test only")
isolate()

import json
import tempfile
import unittest
import zipfile
from copy import deepcopy
from hashlib import sha256
from importlib.machinery import ModuleSpec
from pathlib import Path
from types import ModuleType, SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# Only extract installed Python dependencies. No application code from the archive.
deps = tempfile.TemporaryDirectory(dir=sys.path[0])
unittest.addModuleCleanup(deps.cleanup)
with zipfile.ZipFile('/usr/local/bin/bento-watchdog') as z:
    for path in z.namelist():
        if path.split('/')[0] in {'attr', 'attrs', 'jsonschema', 'jsonschema_specifications',
                                  'referencing', 'rpds', 'typing_extensions.py'}:
            z.extract(path, deps.name)
sys.path.append(deps.name)

sys.modules['tantivy'] = ModuleType('tantivy')  # import only, index access impossible
from medharness import export, full_writer, study_binding
from medharness.pipeline import Harness, State

# Read only the pinned Writer module from git show on stdin. Other dependencies unchanged.
source = sys.stdin.buffer.read()
semantic_tests = sha256(source).hexdigest() == 'f17a5e091d68fd5fe89beefea30a2ec7fe1f87ba40b34b3a671c808dd98612a6'
if not semantic_tests and sha256(source).hexdigest() != '110598b28fcbe069f5a3ad1c0f6c5137b28f136d00d934f7309aaafa44b2213d':
    raise RuntimeError('expected 105d398 or f3c3d5b:medharness/full_writer.py')
BASE = ModuleType('medharness.pinned_writer')
BASE.__spec__ = ModuleSpec(BASE.__name__, loader=None)
exec(compile(source, 'pinned/full_writer.py', 'exec'), vars(BASE))

P1 = dict(enabled=True, order='uses_first', revision='preserve_explicit',
          relation_completion=True, outcome_map='off')
CORE = 'In the ASH trial, sorting errors affected 7% of eligible workers.'
DEFINITION = 'In the ASH trial, eligible workers were aged above 50 years.'
CLAIM = CORE.replace('workers', 'workers aged above 50 years')
OTHER = 'In the ASH trial, 19% of workers misplaced scanners.'


def warehouse(core=CORE, definition=DEFINITION, role='population', extra='', *, third=False):
    s = State('warehouse', 'Compare warehouse sorting errors.')
    for key, name in [('1', 'ASH'), ('2', 'ELM'), ('3', 'OAK')][:3 if third else 2]:
        result = core if key == '1' else CORE.replace('ASH', name)
        method = definition if key == '1' else DEFINITION.replace('ASH', name)
        other = OTHER.replace('ASH', name)
        abstract = ' '.join([f'{name} trial registration NCT0000000{key}.', result, method, other])
        doc = s.docs[key] = dict(key=key, pmid=key, title=f'{name} warehouse', year=2025,
                                 abstract=abstract + (extra if key == '1' else ''))
        lines = Harness.spans_of(None, doc)
        s.spans.update({sp['id']: sp for sp in lines})
        items = [dict(text=result, result=[3], context=[]), dict(text=other, result=[5], context=[4])]
        node = dict(stage='study_map', error=None, **study_binding.graph(
            lines, dict(name=name, identity=2, findings=items, **{role: 4})))
        s.events.append(node)
        verifier = SimpleNamespace(chat=lambda *a, **kw: (dict(supported=True, reason=''), dict(finish='stop')))
        for i, finding in enumerate(node['findings']):
            check = study_binding.check(verifier, node, finding, s.spans, f'P{key}R{i+1}')
            if not check['accepted']:
                raise AssertionError(check)
            s.events.append(check)
            s.answer.append(check['candidate'])
            s.evidence.extend(check['candidate']['spans'])
    s.events.append(dict(stage='scope_pool'))
    return s


def draft(s, text=CLAIM, uses=('U1', 'U1')):
    return [dict(uses=['U3'], text=s.answer[2]['text']), dict(uses=list(uses), text=text),
            dict(uses=['U4'], text=s.answer[3]['text'])]


def deliver(s, rows, module=full_writer, enabled=True, *, settings=None, local=(), reject=(),
            safe=True, edit=None, fail=None, review=None):
    s = deepcopy(s)
    opts = dict(P1, **(settings or {}))
    if enabled is not None:
        opts['guarded_position'] = enabled
    raw, data = {}, {}

    def backend(tag, body):
        if tag in raw:
            raise AssertionError('retry')
        raw[tag] = body
        msg = json.loads(body)
        args = data[tag] = json.loads(msg['messages'][1]['content'])
        if tag == 'write':
            value = dict(sentences=rows)
        elif tag == 'complete' and 'comparisons' in args:
            value = dict(decision='keep', witnesses=[])
        elif tag == 'complete':
            value = {p['position']: p['draft'] for p in args['positions']}
            if edit:
                value['sentence2'] = edit
        elif tag == 'condition_review' and review is not None:
            value = review(args)
        elif tag == 'local':
            votes = [dict(index=c['index'], supported=c['index'] not in local, defect='')
                     for c in args['cases']]
            if fail == 'duplicate':
                votes[-1] = votes[0]
            value = dict(sentences=votes)
        elif tag == 'whole':
            value = dict(reject=list(reject), residual_safe=safe, defect='')
        else:
            raise AssertionError(tag)
        return dict(prompt=200, completion=99, finish='length' if tag == fail else 'stop', value=value)

    module.deliver(SimpleNamespace(cfg=dict(full_writer=opts)), s, backend=backend)
    row = export.render(s, 'warehouse', 'offline')
    if export.verbatim_issues(s) or export.audit([row])['warnings']:
        raise AssertionError('invalid export')
    return SimpleNamespace(log=s.events[-1], raw=raw, data=data, answer=s.answer, row=row,
                           wire=json.dumps(row, ensure_ascii=False).encode())


class GuardedPosition(unittest.TestCase):
    def positive(self, s, rows, **kw):
        before = deepcopy(rows)
        base = deliver(s, rows, BASE, None, **kw)
        r = deliver(s, rows, **kw)
        self.assertEqual(rows, before)
        self.assertEqual(base.log['flags'], [[], ['unlocated_number'], []])
        self.assertEqual(base.log['final_indices'], [1, 3])
        self.assertEqual(list(r.raw), ['write', 'complete', 'local', 'whole'])
        for tag in ('write', 'complete'):
            self.assertEqual(r.raw[tag], base.raw[tag])
        self.assertEqual(r.log['guarded_position']['status'], 'proposed', r.log)
        self.assertEqual(r.log['first_draft'], base.log['first_draft'])
        self.assertEqual(r.log['guarded_position']['original'], s.answer[0]['spans'])
        self.assertEqual(r.log['guarded_position']['added'], '1#a2')
        self.assertEqual(r.log['guarded_position']['position'], 2)
        self.assertEqual(r.log['guarded_position']['checks'], [2, 3])
        self.assertEqual([r.answer[0], r.answer[2]], base.answer)
        self.assertEqual(r.log['uses'], [['U3'], ['U1'], ['U4']])
        self.assertEqual(r.log['final_indices'], [1, 2, 3])
        self.assertEqual(r.log['attempts'], 4)
        text = kw.get('edit', rows[1]['text'])
        self.assertEqual(r.answer[1], dict(text=text, spans=s.answer[0]['spans'] + ['1#a2']))
        excerpts = [s.spans[sid]['text'] for sid in r.answer[1]['spans']]
        for cases, indices in ((r.data['local']['cases'], [3, 2, 1]), (r.data['whole']['answer'], [1, 2, 3])):
            self.assertEqual([case['index'] for case in cases], indices)
            self.assertEqual(cases[1]['text'], text)
            self.assertCountEqual([v['text'] for v in cases[1]['excerpts'].values()], excerpts)
            self.assertNotIn(OTHER, str(cases))
        self.assertEqual(r.row['sentences'][1]['sentence2'], dict(text=text, supported_citations=['2']))
        self.assertEqual(r.row['references'][1]['ref_excerpt'], ' ... '.join(excerpts))
        self.assertNotIn(OTHER, r.wire.decode())
        return r

    def test_missing_definition_duplicate_and_single(self):
        s = warehouse()
        r = self.positive(s, draft(s))
        self.assertEqual(r.log['collapsed_uses_positions'], [2])
        one = self.positive(s, draft(s, uses=['U1']))
        self.assertEqual(r.raw, one.raw)
        self.assertEqual(r.wire, one.wire)
        self.positive(s, draft(s, CORE), edit=CLAIM)

    def test_visit_and_reverse_threshold(self):
        core = CORE.replace('eligible workers', 'workers at the final visit')
        s = warehouse(core, 'In the ASH trial, the final visit was at week 12.', 'conditions')
        self.positive(s, draft(s, core.replace('visit', 'visit (week 12)')))
        s = warehouse(definition=DEFINITION.replace('above', 'below'))
        self.positive(s, draft(s, CLAIM.replace('above', 'below')))

    def same(self, a, b):
        self.assertEqual(list(a.raw), list(b.raw))
        self.assertEqual(a.raw, b.raw)
        self.assertEqual(a.wire, b.wire)
        self.assertEqual(a.answer, b.answer)

        def business(log):
            return {k: v for k, v in log.items() if k not in ('seconds', 'elapsed', 'guarded_position')}

        self.assertEqual(business(a.log), business(b.log))

    def abstain(self, s, rows=None, reason=None):
        rows = draft(s) if rows is None else rows
        r = deliver(s, rows)
        self.same(r, deliver(s, rows, BASE, None))
        audit = r.log['guarded_position']
        self.assertEqual(audit['status'], 'abstained')
        if reason:
            self.assertEqual(audit['reason'], reason)
        self.assertNotIn(2, r.log['final_indices'])
        self.assertEqual(r.log['flags'][1], ['unlocated_number'])
        self.assertNotIn(rows[1]['text'], [a['text'] for a in r.answer])

    def test_scope_alias_and_registration(self):
        for extra in (' The ASH-2 trial was also included.', ' Trial registration NCT00000002.',
                      ' This was a post hoc analysis.', ' This subgroup was exploratory.',
                      ' In the ASH trial, eligible workers were aged below 50 years.'):
            with self.subTest(extra=extra):
                self.abstain(warehouse(extra=extra))
        for label in ('ASH-2', 'ELM'):
            self.abstain(warehouse(definition=DEFINITION.replace('ASH', label)))
        for change in (dict(name='AS'), dict(registrations={}), dict(registrations={'NCT1': ['1#a0']}),
                       dict(registrations={'NCT00000002': ['1#a0']}), dict(error='timeout')):
            s = warehouse()
            s.events[0].update(change)
            self.abstain(s)
        s = warehouse()
        s.events[3]['name'] = 'ASH'
        self.abstain(s, reason='ambiguous_identity')
        s = warehouse()
        s.events.insert(0, deepcopy(s.events[0]))
        self.abstain(s, reason='ambiguous_map')

    def test_no_transfer_despite_identical_number(self):
        # ELM has the requested bound and the same error rate, even when ASH does not.
        s = warehouse(definition=DEFINITION.replace('50', '41'))
        s.question = CLAIM
        self.abstain(s, reason='core_or_condition_mismatch')
        s = warehouse()
        rows = draft(s)
        del s.answer[1]  # ASH still present in history, only ELM offers context in the menu
        rows[0]['uses'] = ['U2']
        rows[2]['uses'] = ['U3']
        self.abstain(s, rows, 'ambiguous_donor')

    def test_result_drift_and_bound_direction(self):
        s = warehouse()
        for text in (CLAIM.replace('errors', 'delays'), CLAIM.replace('7%', '19%'),
                     CLAIM.replace('7%', '50%'), CLAIM.replace('7%', '7'),
                     CLAIM.replace('above', 'below'), CLAIM.replace('above', 'at least'),
                     CLAIM.replace('years', 'months'), CLAIM.replace('ASH', 'ELM'),
                     CLAIM.replace('eligible', 'all'), CLAIM.replace('workers', 'workers post hoc'),
                     CLAIM.replace('years.', 'years at week 12.'), CLAIM.replace('7%', '8%')):
            with self.subTest(text=text):
                self.abstain(s, draft(s, text))
        self.abstain(warehouse(definition=DEFINITION.replace('above', 'below')))
        self.abstain(warehouse(definition=DEFINITION[:-1] + ' and error rates were 7%.'))
        self.abstain(warehouse(definition='In the ASH trial, 50% of workers misplaced scanners.'))
        core = CORE.replace('eligible workers', 'workers at the final visit')
        s = warehouse(core, 'In the ASH trial, the first visit was at week 12.', 'conditions')
        self.abstain(s, draft(s, core.replace('visit', 'visit (week 12)')))

    def test_word_boundary_and_competing_conditions(self):
        for replacement in ('ineligible workers', 'eligible workers aged below 40 years',
                            'eligible workers in the posthoc analysis'):
            core = CORE.replace('eligible workers', replacement)
            s = warehouse(core=core)
            self.abstain(s, draft(s, core.replace('workers', 'workers aged above 50 years')))
        self.abstain(warehouse(extra=' Eligibility required age below 50 years.'))

    def test_donor_order_and_shared_anchor(self):
        s = warehouse()
        # Upstream check and card share the same path object.
        s.answer[1]['spans'][1:] = ['1#a0', '1#a2']
        self.positive(s, draft(s))
        s.answer[1]['spans'].remove('1#a0')
        self.abstain(s, reason='no_shared_identity')
        s = warehouse()
        s.events[0]['edges']['conditions'] = ['1#a2']
        self.abstain(s, reason='wrong_role')

    def test_role_and_source_integrity(self):
        for change in (dict(flags=['number']), dict(accepted=False), dict(response={}),
                       dict(result_ids=['1#a3', '1#a2']), dict(error='timeout')):
            s = warehouse()
            s.events[2].update(change)
            self.abstain(s)
        s = warehouse()
        s.events[0]['edges']['population'] = ['1#a3']
        self.abstain(s, reason='wrong_role')
        s = warehouse()
        s.events[0]['findings'][0]['result'].append('1#a2')
        self.abstain(s)
        s = warehouse()
        s.answer.append(deepcopy(s.answer[1]))
        self.abstain(s, reason='ambiguous_donor')
        s = warehouse()
        s.evidence.remove('1#a2')
        self.abstain(s, reason='invalid_source')
        s = warehouse()
        # Same verbatim text elsewhere in the article does not validate a stale address.
        doc = s.docs['1']
        doc['abstract'] = 'Another line. ' + doc['abstract']
        self.abstain(s, reason='invalid_source')
        s = warehouse()
        s.events.insert(1, dict(stage='scope_pool'))
        self.abstain(s, reason='ambiguous_check')

    def test_veto_and_original_index_guard(self):
        s = warehouse()
        for kwargs in (dict(local=[2]), dict(reject=[2])):
            r = deliver(s, draft(s), **kwargs)
            self.assertEqual(r.log['final_indices'], [1, 3])
            self.assertEqual([a['index'] for a in r.data['whole']['answer']],
                             [1, 3] if 'local' in kwargs else [1, 2, 3])
            self.assertEqual(r.wire, deliver(s, draft(s), BASE, None).wire)
        r = deliver(s, draft(s), local=[1], reject=[3])
        self.assertEqual([a['index'] for a in r.data['whole']['answer']], [2, 3])
        self.assertEqual(r.log['final_indices'], [2])
        self.assertEqual(r.row['sentences'][0]['sentence1']['text'], CLAIM)
        for kwargs in (dict(local=[1, 2, 3]), dict(local=[1], reject=[1]), dict(reject=[4]),
                       dict(reject=[2, 2]), dict(safe=False), dict(fail='duplicate'),
                       dict(fail='local'), dict(fail='whole')):
            with self.subTest(kwargs=kwargs):
                r = deliver(s, draft(s), **kwargs)
                self.assertTrue(r.log['fallback'])
                self.assertEqual(r.answer, s.answer)
                self.assertNotIn(CLAIM, r.wire.decode())

    def test_off_against_pinned_writer(self):
        s = warehouse()
        for rows, kw in ((draft(s), {}), (draft(s, CORE), {}), (draft(s)[1:2], {}),
                         (draft(s), dict(local=[1, 3])), (draft(s), dict(reject=[3])),
                         (draft(s), dict(safe=False)), (draft(s), dict(fail='complete'))):
            base = deliver(s, rows, BASE, None, **kw)
            for enabled in (None, False):
                off = deliver(s, rows, enabled=enabled, **kw)
                self.assertNotIn('guarded_position', off.log)
                self.same(off, base)

    def test_off_path_no_valid_trigger_or_invalid_structure(self):
        s = warehouse()
        more = draft(s)
        more[0]['text'] += ' 89%'
        for rows in (draft(s, CORE), more, draft(s, uses=['U1', 'U3']),
                     draft(s, uses=['U1', 'U2']), draft(s, uses=['U9', 'U9']),
                     draft(s, uses=['U1'] * 3), draft(s, text=CLAIM + ' More.')):
            self.same(deliver(s, rows), deliver(s, rows, BASE, None))
        s.events.extend([dict(stage='unused')] * 2048)
        self.abstain(s, reason='limit')

    def test_existing_relation_offer(self):
        s = warehouse(third=True)
        overview = dict(text='Sorting errors occurred at all three warehouses.', spans=s.answer[0]['spans'])
        s.answer.append(overview)
        rows = [dict(uses=['U7', 'U7'], text=overview['text'])]
        rows.extend(dict(uses=[f'U{i}'], text=s.answer[i-1]['text'].replace('affected', 'involved'))
                    for i in (1, 3, 5))
        base = deliver(s, rows, BASE, None, local=[1])
        self.assertEqual(base.log['relation_completion']['status'], 'keep')
        self.assertEqual(base.log['final_indices'], [2, 3, 4])
        for enabled in (False, True):
            self.same(deliver(s, rows, enabled=enabled, local=[1]), base)

    def test_isolated_position_only_and_completion_drift(self):
        s = warehouse()
        rows = draft(s)
        rows[0]['text'] = CLAIM.replace('ASH', 'ELM')
        self.abstain(s, rows, 'no_isolated_flag')
        rows = draft(s, CORE.replace('errors', 'delays'))
        r = deliver(s, rows, edit=CLAIM)
        self.assertEqual(r.log['guarded_position']['reason'], 'draft_drift')
        self.same(r, deliver(s, rows, BASE, None, edit=CLAIM))

    def test_config_gate(self):
        s = warehouse()
        for change in (dict(relation_completion=False), dict(order='text_first'),
                       dict(relation_witnesses=True), dict(revision='original'),
                       dict(evidence_rebind=True), dict(outcome_map='map')):
            r = deliver(s, draft(s), settings=change)
            self.assertEqual(r.raw, {})
            self.assertTrue(r.log['fallback'])
        self.assertFalse(deliver(s, draft(s), enabled='yes').raw)


if semantic_tests:
    from tests.semantic_position_cases import SemanticPosition

    if sys.argv[1:2] == ['--percent']:
        _, _, path = sys.argv
        del sys.argv[1:]
        previous = Path(path).read_bytes()
        if (sha256(previous).hexdigest() != '68d30ceb4624aacedc0390054935d04523f71c54f7a08e20584539d7f43348d1'
                or sha256(Path(full_writer.__file__).read_bytes()).hexdigest()
                != '84241a6ccc23cca93461d04625e980d4864e43169b9600a9f9c3ab7f97e42eb8'):
            raise RuntimeError('expected 85296d3 semantic_position and unchanged full_writer')
        PREVIOUS = ModuleType('medharness.pinned_semantic')
        PREVIOUS.__spec__ = ModuleSpec(PREVIOUS.__name__, loader=None)
        exec(compile(previous, '85296d3/semantic_position.py', 'exec'), vars(PREVIOUS))
        from tests.percent_position_cases import PercentPosition

unittest.main(verbosity=2)
