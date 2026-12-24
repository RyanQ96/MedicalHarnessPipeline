#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
(cd docs/fast_r2w && sha256sum -c PLAN.sha256)
sha256sum --quiet -c docs/fast_r2w/SHA256SUMS
"${PY:-$HOME/MedicalHarness/.venv/bin/python}" -IB - <<'PY'
from hashlib import sha256
from pathlib import Path
import sys,unittest
sys.path[:0]=[str(Path.cwd()),str(Path('tests').resolve())]
import test_fast_r2w as fixture
checks=unittest.defaultTestLoader.loadTestsFromModule(fixture)
if not unittest.TextTestRunner().run(checks).wasSuccessful():
    raise SystemExit(1)
for label,prompt in [('R2',fixture.fast_core.WRITE_POINTERS),('R2-W',fixture.fast_core.WRITE_SYNTHESIS)]:
    print(label, 'system bytes',len(prompt.encode()),'SHA256',sha256(prompt.encode()).hexdigest())
for extra in (False,True):
    base=fixture.exercise('r2',extra=extra)[1]
    s,w,row=fixture.exercise(extra=extra)
    print('Fictional inventory',len(w),'reserved',s.events[-1]['reserved'],
          'wire bytes delta',sum(len(w[k])-len(base[k]) for k in w),
          'changed stages',[k for k in w if w[k]!=base[k]])
PY
