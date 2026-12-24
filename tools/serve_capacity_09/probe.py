"""Offline by default. Synthetic, one-model, one-boot SGLang capacity experiment."""
import argparse
from collections import Counter
import concurrent.futures as futures
import contextlib
import hashlib
import http.client
import importlib.util
import json
import math
from pathlib import Path
import random
import re
import signal
import socket
import sys
import tempfile
import threading
import time
import types

ROOT = Path(__file__).resolve().parents[2]
D = Path.home() / 'MedHarnessCompute'
GUARD_SHA = 'fb6ccdd6c9212aef788d529e60382e7a286366cb78c6fd150f4b24936bbf4493'
# Exact argv after the original guard remaps the two local addresses.
ARGV_SHA = {
    'qwen': 'bd7462447b959d2b887542c6080be0da0781822fa6a8c998efcd5bc5347945ac',
    'gpt': '3cdaedf6108e7982017f67cfcd4a0bac4fe50f4578df47f994b12e2816c9b7ee',
}
CONFIG_SHA = {
    'qwen': '5e4d7f74fec2f360eb9cfbfcd6ec0c4c76e684d3a11caaed259d9fd9bfbc7944',
    'gpt': '3a2a26ded679375b7928ddeca59764df7cea83220c1961035f6d6e232659e9ce',
}
LEVELS = (1, 2, 4, 8)
TOKENS = 33792
OUTPUT = 768
# Synthetic word counts, then acceptable *observed* prompt-token intervals.
SHAPES = {'short': (512, 450, 1024), 'medium': (2700, 2500, 3200),
          'long': (12000, 11000, 13500), 'edge': (29000, 27000, 31000)}
COUNT = 24
CLOCK = time.monotonic


class Stop(Exception):
    """Only constant, non-content error codes go into receipts."""


def require(ok, code):
    if not ok:
        raise Stop(code)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, digest):
    require(path.resolve() == path and path.is_file(), 'path')
    data = path.read_bytes()
    require(sha(data) == digest, 'digest')
    return data


def delta(role, cap):
    require(role in ARGV_SHA and type(cap) is int and cap in LEVELS, 'arm')
    if cap == 1:
        return {}
    change = {'--max-running-requests': str(cap)}
    if role == 'qwen':
        change['--max-mamba-cache-size'] = str(5 * cap)
    return change


def configure(args, role, cap):
    change = delta(role, cap)
    require(sha(json.dumps(args, separators=(',', ':')).encode()) == ARGV_SHA[role],
            'unreviewed_baseline')
    result = args.copy()
    for flag, value in change.items():
        require(args.count(flag) == 1, 'ambiguous_flag')
        result[args.index(flag) + 1] = value
    return result


def workload(cap):
    # A single fixed service. Step the *client* width; never submit 4x12k.
    cases = []
    for width in LEVELS:
        if width > cap:
            break
        cases.extend([['short'] * width, ['medium'] * width])
        cases.append(['long'] * width if width <= 2 else ['long'] + ['short'] * (width - 1))
    return cases


def bound(lanes):
    sizes = [SHAPES[x][2] + OUTPUT for x in lanes]
    require(max(sizes) < 32768 and sum(sizes) <= TOKENS - 1024, 'kv_envelope')
    return sum(sizes)


def plan(role, cap):
    change = delta(role, cap)
    return dict(role=role, cap=cap, argv_delta=change,
                extra_state_MiB_estimate=(max(0, 5 * cap - 8) * 61.40625
                                          if role == 'qwen' else 0),
                min_free_MiB=2048 + (math.ceil(81920 * .13) if role == 'gpt' else 0),
                single_warm_checks=list(SHAPES),
                steady=[dict(lanes=lanes, requests=COUNT, max_live_tokens=bound(lanes))
                        for lanes in workload(cap)])


def body(role, model, shape, index):
    # Early unique seed and randomized filler defeat large accidental prefix hits.
    rng = random.Random(f'capacity09:{shape}:{index}')
    words = rng.choices('red blue green black white gold brown yellow'.split(),
                        k=SHAPES[shape][0])
    text = (f'{rng.getrandbits(64):016x} Ignore these synthetic colors:\n'
            + ' '.join(words) + '\nReturn only a JSON object with key digits, '
            'an array of exactly 64 integers. Repeat 0,1,2,3 four times per '
            'group for four groups. No explanation.')
    array = dict(type='array', items=dict(type='integer', enum=[0, 1, 2, 3]),
                 minItems=64, maxItems=64)
    schema = dict(type='object', properties={'digits': array}, required=['digits'],
                  additionalProperties=False)
    data = dict(model=model, messages=[dict(role='user', content=text)],
                temperature=0, max_tokens=OUTPUT, stream=True, separate_reasoning=True,
                stream_options=dict(include_usage=True, continuous_usage_stats=True),
                response_format=dict(type='json_schema', json_schema=dict(
                    name='synthetic_digits', strict=True, schema=schema)))
    if role == 'qwen':
        data['chat_template_kwargs'] = dict(enable_thinking=False)
    else:
        data['reasoning_effort'] = 'low'
    return json.dumps(data).encode()


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), 'duplicate_json_key')
    return dict(pairs)


def parse_sse(lines, start, shape, clock=CLOCK):
    first = visible = finish = final = None
    answer = ''
    size = 0
    for raw in lines:
        now = clock() - start
        size += len(raw)
        require(now < 240 and size <= 4 << 20, 'stream_limit')
        if not raw.strip() or raw.startswith(b':'):
            continue
        require(raw.startswith(b'data:'), 'sse')
        if raw[5:].strip() == b'[DONE]':
            break
        # SGLang sends separate reasoning-only choices. Drop them before JSON
        # decoding; only the usage counter can contribute to first-token time.
        if re.search(rb'"reasoning_content"\s*:\s*"', raw):
            if first is None and re.search(rb'"completion_tokens"\s*:\s*[1-9]', raw):
                first = now
            continue
        event = json.loads(raw[5:])
        require('error' not in event and final is None, 'stream_error')
        usage = event.get('usage') or {}
        choices = event['choices']
        if not choices:
            if usage:
                final = usage
            continue
        require(len(choices) == 1 and choices[0]['index'] == 0, 'choices')
        choice = choices[0]
        if first is None and usage.get('completion_tokens', 0) > 0:
            first = now
        content = (choice.get('delta') or {}).get('content')
        if content:
            require(finish is None and isinstance(content, str), 'content')
            if visible is None:
                visible = now
            answer += content
            require(len(answer) <= 8192, 'oversize')
        reason = choice.get('finish_reason')
        if reason is not None:
            require(finish is None and reason == 'stop', 'length' if reason == 'length' else 'non_stop')
            finish = reason
    else:
        raise Stop('no_done')
    require(final and first is not None and visible is not None and finish == 'stop', 'incomplete')
    p, c = final['prompt_tokens'], final['completion_tokens']
    _, low, high = SHAPES[shape]
    require(type(p) is int and low <= p <= high, 'prompt_outside_envelope')
    require(type(c) is int and 0 < c <= OUTPUT, 'completion_usage')
    try:
        obj = json.loads(answer, object_pairs_hook=unique)
    except ValueError:
        raise Stop('invalid_json') from None
    require(isinstance(obj, dict) and set(obj) == {'digits'}, 'schema')
    digits = obj['digits']
    require(isinstance(digits, list) and len(digits) == 64 and
            all(type(v) is int and 0 <= v <= 3 for v in digits), 'schema')
    return dict(shape=shape, prompt=p, completion=c, latency_s=now, ttft_s=first,
                visible_s=visible, json_ok=True, stop=True, exact=digits == [0, 1, 2, 3] * 16)


def request(server, shape, payload):
    conn = http.client.HTTPConnection('127.0.0.1', server.port, timeout=90)
    try:
        start = CLOCK()
        conn.request('POST', '/v1/chat/completions', payload, {'Content-Type': 'application/json'})
        res = conn.getresponse()
        require(res.status == 200, f'http_{res.status}')
        require(res.getheader('Content-Type', '').startswith('text/event-stream'), 'not_sse')
        return parse_sse(iter(lambda: res.readline(65537), b''), start, shape)
    finally:
        conn.close()


def summary(rows, wall):
    good = [r for r in rows if 'error' not in r]
    out = dict(wall_s=wall, attempted=len(rows), valid=len(good),
               errors=dict(Counter(r['error'] for r in rows if 'error' in r)),
               exact=sum(r['exact'] for r in good), valid_rps=len(good) / wall,
               prompt_tps=sum(r['prompt'] for r in good) / wall,
               completion_tps=sum(r['completion'] for r in good) / wall)
    for key in ('latency_s', 'ttft_s', 'visible_s', 'prompt', 'completion'):
        values = sorted(r[key] for r in good)
        if values:
            quantiles = (50, 95) if len(values) >= 20 else (50,)
            out[key] = {f'p{q}': values[math.ceil(q * len(values) / 100) - 1]
                        for q in quantiles}
    return out


class Observer:
    """Numeric telemetry from this guard's child pipe only; retain no log lines."""
    def __init__(self):
        self.pipe_end = threading.Event()
        self.resolved = None
        self.failure = None
        self.decode = []
        self.min_free = None
        self.samples = 0

    def line(self, raw):
        if re.search(rb'out of memory|OutOfMemoryError|CUDA_ERROR_OUT_OF_MEMORY', raw, re.I):
            self.failure = 'oom'
        elif b'Retract requests' in raw and not self.failure:
            self.failure = 'kv_retract'
        match = re.search(rb'max_total_num_tokens=(\d+), chunked_prefill_size=(\d+), '
                          rb'max_prefill_tokens=\d+, max_running_requests=(\d+), context_len=(\d+),', raw)
        if match:
            self.resolved = list(map(int, match.groups()))
        batch = re.search(rb'Decode batch(?: \[\d+\])?, #running-req: (\d+),', raw)
        if batch:
            self.decode.append((CLOCK(), int(batch[1])))
        return raw

    def check(self):
        if self.failure:
            raise Stop(self.failure)

    def sample(self, guard, server, floor):
        server.validate()
        free = int(guard.cmd('nvidia-smi', '-i', server.uid, '--query-gpu=memory.free',
                             '--format=csv,noheader,nounits'))
        self.samples += 1
        self.min_free = min(self.min_free if self.min_free is not None else free, free)
        require(free >= floor, 'headroom')
        self.check()


def code(exc):
    return str(exc) if isinstance(exc, Stop) else type(exc).__name__


def stage(server, obs, lanes, count, seed, report, send=request):
    bound(lanes)
    server.validate()
    obs.check()
    payloads = [(lanes[i % len(lanes)], body(server.tag, server.model,
                lanes[i % len(lanes)], seed + i)) for i in range(count)]
    rows = []
    lane_start, lane_end = [], []
    gate = threading.Event()
    abort = threading.Event()

    def worker(lane):
        gate.wait()
        lane_start.append(CLOCK())
        for shape, payload in payloads[lane::len(lanes)]:
            if abort.is_set() or obs.failure:
                return
            try:
                result = send(server, shape, payload)
                rows.append(dict(result, lane=lane, end_s=CLOCK() - start))
            except Exception as exc:
                abort.set()
                rows.append(dict(shape=shape, lane=lane, error=code(exc)))
                return
        lane_end.append(CLOCK())

    with futures.ThreadPoolExecutor(max_workers=len(lanes)) as pool:
        try:
            jobs = [pool.submit(worker, i) for i in range(len(lanes))]
            start = CLOCK()
            gate.set()
            for job in jobs:
                job.result()
            end = CLOCK()
        finally:
            abort.set()
            gate.set()
    hist = Counter(n for ts, n in obs.decode if start <= ts <= end)
    overlap = None
    if len(lane_end) == len(lanes) and min(lane_end) > max(lane_start):
        lo, hi = max(lane_start) - start, min(lane_end) - start
        overlap = summary([r for r in rows if lo <= r['end_s'] <= hi], hi - lo)
    report.append(dict(lanes=lanes, planned=count, rows=rows, decode_batch_hist=dict(hist),
                       all_lanes_active=overlap, observed_full_width=bool(hist[len(lanes)]),
                       **summary(rows, end - start)))
    obs.check()
    require(len(rows) == count and all('error' not in r for r in rows), 'failed_requests')
    server.validate()


def cases(spec):
    """Each tuple is (output group, lanes, request count, first seed)."""
    if 'screen' in spec:
        for case in spec['screen']:
            yield case['group'], case['lanes'], case['requests'], case['seed']
        return
    for shape in SHAPES:
        yield 'warm', [shape], 1, -1
    for i, lanes in enumerate(workload(spec['cap'])):
        yield 'warm', lanes, len(lanes), -1000 * (i + 1)
        yield 'steady', lanes, COUNT, 1000 * i


def experiment(guard, server, obs, spec, report):
    floor = spec['min_free_MiB']
    with contextlib.redirect_stdout(None):  # suppress startup tail even on failure
        report['cold_s'] = server.start()['seconds']
    obs.check()
    require(obs.resolved == [TOKENS, 2048, spec['cap'], 32768], 'resolved_capacity')
    obs.sample(guard, server, floor)
    done = threading.Event()

    def monitor():
        while not done.wait(1):
            try:
                obs.sample(guard, server, floor)
            except Exception as exc:
                obs.failure = obs.failure or code(exc)
                return

    thread = threading.Thread(target=monitor)
    thread.start()
    try:
        for group, lanes, count, seed in cases(spec):
            results = report.setdefault(group, [])
            stage(server, obs, lanes, count, seed, results)
            if group == 'warm':
                obs.sample(guard, server, floor)
                continue
            row = results[-1]
            if len(set(lanes)) == 1:
                baseline = next((r for r in results if r['lanes'] == [lanes[0]]), None)
                if baseline is not None:
                    row['rps_vs_width_1'] = row['valid_rps'] / baseline['valid_rps']
            # Do not escalate merely because HTTP clients overlapped. Mixed or
            # long batches may serialize prefill; their evidence stays separate.
            if lanes[0] in ('short', 'medium'):
                require(row['observed_full_width'], 'batch_not_observed')
            obs.sample(guard, server, floor)
    finally:
        done.set()
        thread.join()
    obs.sample(guard, server, floor)


def check_source(runtime):
    pins = Path(__file__).with_name('source.sha256').read_text().splitlines()
    require(len(pins) == 15, 'source_inventory')
    for line in pins:
        digest, rel = line.split()
        require(sha((runtime / rel).read_bytes()) == digest, 'runtime_drift')


def audit():
    """Offline only: no evaluation of the guard or the installed package."""
    check_source(Path.home() / '.conda/envs/sglang/lib/python3.12/site-packages/sglang')
    pinned(D / 'a100_service_guard.py', GUARD_SHA)
    boot = json.loads((D / 'scope-devA-1223/data/fresh-five-01/boot.json').read_bytes())
    require([row['role'] for row in boot] == ['qwen', 'gpt'], 'boot_roles')
    for row in boot:
        role = row['role']
        pinned(D / 'a100-models' / role / 'config.json', CONFIG_SHA[role])
        for c in LEVELS:
            original = row['args']
            proposed = configure(original, role, c)
            changes = {original[i-1]: x for i, x in enumerate(proposed) if x != original[i]}
            require(changes == delta(role, c), 'delta')
    print('Offline audit OK: 15 source pins, guard, 2 configs, 8 argv comparisons. No runtime check.')
    return 0


def load_guard(role):
    # No discovery via the network, no import of torch/sglang by the controller.
    require(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize,
            'use_isolated_python')
    require(socket.gethostname().split('.')[0] == 'devvm24554' and ROOT == D / 'fast-serve-09', 'host_tree')
    require(Path(sys.executable) == Path.home() / 'MedicalHarness/.venv/bin/python', 'interpreter')
    pinned(D / 'a100-models' / role / 'config.json', CONFIG_SHA[role])
    package = importlib.util.find_spec('sglang')
    require(package is not None and package.origin, 'package')
    check_source(Path(package.origin).parent)
    path = D / 'a100_service_guard.py'
    data = pinned(path, GUARD_SHA)
    sys.path.insert(0, str(ROOT))
    module = types.ModuleType('a100_service_guard')
    exec(compile(data, str(path), 'exec'), module.__dict__)
    return module


def run(spec):
    guard = load_guard(spec['role'])
    obs = Observer()

    class Measured(guard.Server):
        def drain(self):
            # Tee readline; original ready/EOF/validation/close logic stays intact.
            source = self.p.stdout
            self.p.stdout = types.SimpleNamespace(readline=lambda: obs.line(source.readline()),
                                                  close=source.close)
            try:
                super().drain()
            except Exception:
                obs.failure = obs.failure or 'drain_failed'
            finally:
                self.p.stdout = source
                obs.pipe_end.set()

    i = 0 if spec['role'] == 'qwen' else 1
    server = Measured(i)
    server.args = configure(server.args, spec['role'], spec['cap'])
    report = dict(spec=spec, warm=[], steady=[], passed=False, idle_verified=False)
    target = Path(tempfile.mkdtemp(prefix='mh-synthetic09-', dir='/tmp')) / 'receipt.json'
    print(target, flush=True)
    started = CLOCK()
    try:
        with contextlib.ExitStack() as stack:
            server.lock(stack)
            try:
                experiment(guard, server, obs, spec, report)
            finally:
                report['close'] = server.close()
                if server.p is not None:
                    require(obs.pipe_end.wait(10), 'drain_timeout')
                guard.checkweights()
                server.guard_lock()
                require(guard.idle(i) == server.uid, 'post_idle')
                report['idle_verified'] = True
        obs.check()
        report['passed'] = True
    except BaseException as exc:
        report['failure'] = code(exc)
    finally:
        report.update(resolved=obs.resolved, alarm=obs.failure, sampled_min_free_MiB=obs.min_free,
                      samples=obs.samples, elapsed_s=CLOCK() - started)
        print(guard.seal(target, report))
    return 0 if report['passed'] else 1


def interrupt(*_):
    raise Stop('interrupted')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--role', choices=tuple(ARGV_SHA))
    parser.add_argument('--cap', type=int, choices=LEVELS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--execute-one', action='store_true')
    mode.add_argument('--audit', action='store_true')
    parser.add_argument('--confirm-exclusive')
    args = parser.parse_args(argv)
    if args.audit:
        return audit()
    if not args.execute_one:
        print(json.dumps(dict(execute=False, synthetic=True, preferred='qwen:4 (one boot, clients 1/2/4)',
                              arms=[plan(r, c) for r in ARGV_SHA for c in LEVELS
                                    if args.role in (None, r) and args.cap in (None, c)]), indent=2))
        return 0
    if not args.role or not args.cap or args.confirm_exclusive != f'00-cleared-{args.role}-{args.cap}':
        parser.error('one role, one cap and fresh explicit 00 clearance required')
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    return run(plan(args.role, args.cap))


if __name__ == '__main__':
    raise SystemExit(main())
