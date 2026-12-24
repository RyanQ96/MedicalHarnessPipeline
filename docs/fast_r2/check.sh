#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.."
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
(cd docs/fast_r2 && sha256sum -c PLAN.sha256)
sha256sum --quiet -c docs/fast_r2/SHA256SUMS
"${PY:-$HOME/MedicalHarness/.venv/bin/python}" -IB - <<'PY'
import json, sys, unittest
from pathlib import Path
sys.path[:0]=[str(Path.cwd()),str(Path('tests').resolve())]
import test_fast_r2 as fixtures
tests=unittest.defaultTestLoader.loadTestsFromModule(fixtures)
if not unittest.TextTestRunner().run(tests).wasSuccessful():
    raise SystemExit(1)
def size(v):
    return len(json.dumps(v,ensure_ascii=False,separators=(',',':')).encode())
print('inventory only | mode extra reserved sentences request_bytes mock_reply_bytes')
for extra in (False,True):
    for mode in ('v3','r2'):
        s,w,row,replies=fixtures.run(mode,extra)
        print(mode, extra,s.events[-1]['reserved'],len(row['sentences']),sum(map(len,w.values())),sum(map(size,replies.values())))
PY
