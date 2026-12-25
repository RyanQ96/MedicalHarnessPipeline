#!/usr/bin/env bash
# Run from this worktree. Inject only the pinned Writer source and toy inputs.
set -euo pipefail
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GIT_NO_LAZY_FETCH=1
base=6b5c4c1033c2378a0538d5bef91f7c047e24b73f
git diff --exit-code "$base" -- medharness ':!medharness/full_writer.py' ':!medharness/outcome_navigation.py' configs
"${PYTHON:-python}" -IB - 3< <(git show "$base:medharness/full_writer.py") <<'PY'
import os, sys, types, unittest
from hashlib import sha256
def offline(event, _):
    if event.startswith('socket.') or event == 'subprocess.Popen':
        raise AssertionError(event)
sys.addaudithook(offline)
sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), 'tests')]
import test_outcome_navigation as provenance
import test_outcome_w1 as cases
modules = [provenance, cases]
suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(m) for m in modules)
if not unittest.TextTestRunner().run(suite).wasSuccessful():
    sys.exit(1)
parent = types.ModuleType('medharness._parent_writer')
parent.__package__ = 'medharness'
with os.fdopen(3, 'rb') as stream:
    source = stream.read()
assert sha256(source).hexdigest() == '4fc1795ba22714fa47fb99008c4c274f5a5e043a05fa0b203bb430eb2eac742f'
exec(compile(source, '<pinned-parent>', 'exec'), vars(parent))
identical = triggered = 0
for state in (cases.fixture(), cases.fixture(named=False)):
    for completion in (True,False):
        base = dict(cases.OFF, relation_completion=completion)
        treatment = dict(base, outcome_navigation=True)
        preview = cases.fw.navigation_preflight(state, treatment)
        active = preview['audit']['eligible']
        assert active == ('CEDAR' in state.answer[0]['text'])
        if completion:
            print('synthetic', 'eligible', active, 'original', preview['control_sha256'],
                  'candidate', preview['candidate_sha256'], 'bytes_added', preview['delta_bytes'])
        for outcome in [{}, dict(reject=[1]), dict(whole=[1]), dict(safe=False),
                        dict(rows=[cases.ONE]), dict(broken=('complete',dict(finish='length')))]:
            control, old, summary = cases.replay(state, base, writer=parent, **outcome)
            assert control['write'] == preview['control']
            for opt in [base, dict(base, outcome_navigation=False), treatment]:
                calls, new, result = cases.replay(state, opt, **outcome)
                if active and opt == treatment:
                    assert calls == dict(control, write=preview['candidate'])
                    if summary['fallback']:
                        assert not new.answer and result['outcome_navigation']['blocked_upstream_fallback']
                    else:
                        assert new.answer == old.answer and new.evidence == old.evidence
                    triggered += 1
                else:
                    assert control == calls and cases.stable(old) == cases.stable(new)
                    identical += 1
print('parent parity cases', identical, 'active input-only cases', triggered)
PY
