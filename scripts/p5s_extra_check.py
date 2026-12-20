"""Authorized independent coordinator batch; supervisor hard timeout 900s."""
import os
import sys
from hashlib import sha256
from pathlib import Path

script = Path('../wt-p5-verifier-probe-97478af1/scripts/p5_role_probe.py')
if sha256(script.read_bytes()).hexdigest() != 'de34e4d2c90fedf2fbb87f92275ee0b2821637f04377aff1c0d9c528a6c4fcc1':
    raise ValueError('probe script drift')
os.execv(sys.executable, [sys.executable, '-B', str(script), '--input',
                          '../2026-12-20-competition-p5-97478af1/test_packets.json', '--mode', 'all',
                          '--output', 'data/p5s/coord-v.json', '--live', '--base-url', 'http://127.0.0.1:31652',
                          '--model', 'openai/gpt-oss-20b', '--reasoning-effort', 'low'])
