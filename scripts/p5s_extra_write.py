"""Authorized independent coordinator batch; supervisor hard timeout 900s."""
import os
import sys
from hashlib import sha256
from pathlib import Path

script = Path('../2026-12-20-competition-p5-97478af1/scope_live.py')
if sha256(script.read_bytes()).hexdigest() != 'd0323fcd23fc0ad8dcec1299036fb5560d92305eb4bdaa205857c7ab450a3230':
    raise ValueError('scope script drift')
os.execv(sys.executable, [sys.executable, '-B', str(script), '--live', '--port', '31651',
                          '--output', 'data/p5s/coord-scope.jsonl'])
