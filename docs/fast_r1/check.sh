#!/bin/bash
# Offline. Only this branch's fictional stock fixture and the pinned parent source.
set -euo pipefail
cd "$(dirname "$0")/../.."
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
PY=${PY:-"$HOME/MedicalHarness/.venv/bin/python"}
(cd docs/fast_r1 && sha256sum -c PLAN.sha256)
sha256sum --quiet -c docs/fast_r1/SHA256SUMS
"$PY" -IB - <<'PY'
from pathlib import Path
import subprocess, sys, types
sys.path[:0] = [str(Path.cwd()), str(Path('tests').resolve())]
parent = '523c21f99fefdff1cc092b1761efbad7b5191bb3'
name = 'medharness.fast_core'
source = subprocess.check_output(['git','show',parent+':medharness/fast_core.py'])
import medharness
baseline = types.ModuleType(name)
baseline.__package__ = 'medharness'
sys.modules[name] = medharness.fast_core = baseline
exec(compile(source, 'fast_core_at_523c21f.py', 'exec'), baseline.__dict__)
from test_fast_r1 import exercise, fast, frozen, signature
assert fast is baseline
for extra, label in enumerate(['normal','conflict']):
    b,s,row = exercise('v3',extra=bool(extra))
    assert s.events[-1]['status']=='delivered'
    assert signature(b,row)==frozen()[label]
print('Parent 523c21f: 13 synthetic requests + 2 renders verified')
PY
run_inventory() {
  "$PY" -IB -c 'import runpy,sys; sys.path.insert(0,sys.argv[1]); sys.argv=sys.argv[2:]; runpy.run_path(sys.argv[0],run_name="__main__")' "$PWD" tests/test_fast_r1.py "$@"
}
run_inventory
run_inventory --measure | cmp docs/fast_r1/inventory_bytes.json -
echo "R1 inventory bytes verified. No inference."
