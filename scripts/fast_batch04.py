"""Experimental bounded Harness runner, not a launcher or competition-scale certification.

Run only in an authorized deployment, with the service owner already supervising
loopback 32571 (Qwen), plus 32572 (GPT) unless fast.admission='qwen'. Override
example URLs in the deployment TOML; the client rejects other hosts/ports.
Record T0=time.monotonic_ns() on this host BEFORE launching any service, then:
  ... run --enable-local-pair --config CFG --questions INPUT --out NEW --batch-start-ns T0
  ... replay NEW
Without T0 this is a warm diagnostic only. NEW/STOP blocks future POSTs. Fast
requires the fast_core commit in the same checkout; this runner never imports
another worktree. All batch rows are submitted together before shared Harness
initialization; delivery is the ordered JSONL flush, not the completion of a model
call. batch_wall_s runs through ordered export and checksums. Metrics calculations
are postprocessing. within_60s is null for fake/warm runs and never asserts quality.
"""
import time

START = time.monotonic()

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from medharness import cli
from scripts.batch04.dispatch import LocalPair, check, encode
from scripts.batch04.metrics import replay
from scripts.batch04.runner import FastHarness as Harness, execute, limits


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    report = sub.add_parser('replay', help='recompute metrics from an existing batch; no inference')
    report.add_argument('out', type=Path)
    run = sub.add_parser('run', help='requires an authorized, already supervised local endpoint pair')
    run.add_argument('--enable-local-pair', required=True, action='store_true')
    run.add_argument('--config', required=True, type=Path)
    run.add_argument('--questions', required=True, type=Path)
    run.add_argument('--out', required=True, type=Path)
    run.add_argument('--batch-start-ns', type=int, help='same-host monotonic_ns before service startup; omit for warm diagnostics')
    for name, default in [('workers', 6), ('qwen', 6), ('verifier', 4), ('queue', 32),
                          ('wait-s', 900), ('budget', 200)]:
        run.add_argument('--' + name, type=int, default=default)
    args = parser.parse_args(argv)
    if args.command == 'replay':
        print(encode(replay(args.out)))
        return 0
    check(Path.cwd() == ROOT and Path(cli.__file__).resolve().parent == ROOT / 'medharness'
          and Path(sys.modules[Harness.__module__].__file__).resolve() == ROOT / 'medharness/pipeline.py',
          'wrong_checkout')
    cfg = cli.load_config(args.config)
    pairs = cli.load_questions(args.questions)
    caps = limits(args.workers, args.qwen, args.verifier, args.queue, args.wait_s, args.budget)

    def guard():
        check(not (args.out / 'STOP').exists(), 'stop_requested')

    origin = args.batch_start_ns / 1e9 if args.batch_start_ns is not None else START
    result = execute(cfg, pairs, args.out, caps, LocalPair(cfg, guard), origin=origin,
                     runner_start=START, external_start=args.batch_start_ns is not None)
    print(encode(result))
    return int(bool(result['failed'] or result['fatal'] or result['within_60s'] is False))


if __name__ == '__main__':
    raise SystemExit(main())
