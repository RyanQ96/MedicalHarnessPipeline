"""Private P5.M server lifetime. The caller owns probes, requests and costs.

Use the existing SGLang interpreter. Attempt 2 requires an independently
documented infrastructure failure. Startup errors are bounded. All post-startup child logs are discarded.
"""

from collections import deque
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess as sp
import sys
import tempfile
import threading
import time

import psutil

from scripts.p5m_settings import CONTEXT, GPT, QWEN, REVISIONS

BASE = Path(__file__).resolve().parents[1] / 'data/p5m/service'
CACHE = Path('/home/qiurui96/.cache/huggingface/hub')
STUBS = Path('/home/qiurui96/.conda/envs/sglang/targets/x86_64-linux/lib/stubs')
PORTS = {QWEN: 31961, GPT: 31962}
PARSERS = {QWEN: 'qwen3', GPT: 'gpt-oss'}
HOST = '127.0.0.1'


def _check_idle(port):
    def query(kind, fields):
        return sp.check_output(
            ['nvidia-smi', '-i', '2', '--query-' + kind + '=' + fields,
             '--format=csv,noheader,nounits'], text=True, timeout=15,
        ).strip()

    memory, utilization, uuid = map(str.strip, query('gpu', 'memory.used,utilization.gpu,uuid').split(','))
    if not re.fullmatch(r'GPU-[0-9a-fA-F-]{36}', uuid):
        raise RuntimeError('GPU 2 identity unavailable')
    if int(memory) > 256 or int(utilization) > 1 or query('compute-apps', 'pid'):
        raise RuntimeError('GPU 2 occupied')
    for p in (port, port + 100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((HOST, p))
    return uuid


def _launch_args(model, base, uuid):
    snapshot = CACHE / ('models--' + model.replace('/', '--')) / 'snapshots' / REVISIONS[model]
    shards = list(snapshot.glob('*.safetensors'))
    if (not (snapshot / 'config.json').is_file() or not shards
            or not all(p.is_file() for p in shards)):
        raise RuntimeError('Incomplete pinned local model cache')
    if not (STUBS / 'libcuda.so').is_file():
        raise RuntimeError('SGLang CUDA link stub unavailable')
    # Allowlist child environment. Keep link-time stubs out of LD_LIBRARY_PATH.
    env = {k: os.environ[k] for k in ('PATH', 'LANG', 'LC_ALL', 'LD_LIBRARY_PATH',
                                      'CONDA_PREFIX', 'CUDA_HOME', 'CUDA_PATH') if k in os.environ}
    temp = base / 't'
    temp.mkdir(mode=0o700)
    env.update(
        HOME=str(base), XDG_CACHE_HOME=str(base / 'cache'), HF_HOME=str(base / 'hf'),
        HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
        DO_NOT_TRACK='1', SGLANG_ENABLE_JIT_DEEPGEMM='0', CUDA_VISIBLE_DEVICES=uuid,
        PYTHONDONTWRITEBYTECODE='1', OMP_NUM_THREADS='4', GLOO_SOCKET_IFNAME='lo',
        NCCL_SOCKET_IFNAME='lo', TORCHINDUCTOR_COMPILE_THREADS='2', NO_PROXY='127.0.0.1,localhost',
        TMPDIR=str(temp), SGLANG_CACHE_DIR=str(base / 'sg-cache'), TRITON_CACHE_DIR=str(base / 'triton'),
        TORCHINDUCTOR_CACHE_DIR=str(base / 'inductor'), CUDA_CACHE_PATH=str(base / 'cuda-cache'),
        LIBRARY_PATH=os.pathsep.join(map(str, (STUBS.parent, STUBS, STUBS.parents[3] / "lib"))),
    )
    port = PORTS[model]
    cmd = [sys.executable, '-B', '-m', 'sglang.launch_server', '--model-path', str(snapshot),
           '--served-model-name', model, '--host', HOST, '--port', str(port),
           '--dist-init-addr', f'{HOST}:{port + 100}', '--mem-fraction-static', '0.68',
           '--context-length', str(CONTEXT), '--max-running-requests', '8',
           '--cuda-graph-max-bs-decode', '8', '--disable-flashinfer-autotune',
           '--disable-prefill-cuda-graph', '--attention-backend', 'triton',
           '--moe-runner-backend', 'triton', '--constrained-json-disable-any-whitespace',
           '--reasoning-parser', PARSERS[model]]
    return cmd, env


def _drain(pipe, ready, done, startup):
    # Bounded startup diagnostics only. Permanently discard output at readiness.
    try:
        for line in iter(lambda: pipe.readline(8192), b''):
            if b'server is fired up' in line.lower() or b'server is ready to serve' in line.lower():
                startup.clear()
                ready.set()
            elif not ready.is_set():
                startup.append(line[-1024:])
    finally:
        done.set()
        ready.set()


def _stop(proc):
    # Only this launch's new process group. Never signal a process by port.
    def send(sig):
        try:
            os.killpg(proc.pid, sig)
        except ProcessLookupError:
            pass

    send(signal.SIGTERM)
    try:
        proc.wait(timeout=45)
    except sp.TimeoutExpired:
        send(signal.SIGKILL)
        proc.wait(timeout=15)
    else:
        # Workers may outlive the group leader.
        send(signal.SIGKILL)


def _record(base, phase, **items):
    with (base / (phase + '.json')).open('x') as f:
        json.dump(dict(time=time.time(), **items), f, sort_keys=True)


@contextmanager
def serving(model, attempt):
    """Yield (server_pid, localhost_port) upon startup and verified ownership."""
    if model not in PORTS or type(attempt) is not int or attempt not in (1, 2):
        raise ValueError('Expected pinned model and attempt 1 or 2')
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError('Use the supervising main thread')
    port = PORTS[model]
    name = 'q' if model == QWEN else 'g'
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Python multiprocessing adds /pymp-*/listener-*, exceeding AF_UNIX limits
    # for the full worktree path. A private short alias holds no actual cache.
    with (BASE / '.lock').open('a') as lock, tempfile.TemporaryDirectory(
            dir='/tmp', prefix='p5m-') as short:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        base = BASE / (name + str(attempt))
        if attempt == 2 and not (BASE / (name + '1')).is_dir():
            raise ValueError('No first attempt')
        base.mkdir(mode=0o700)
        proc = thread = None
        saved = {}
        interrupted = []

        def abort(signum, _frame):
            interrupted.append(signum)
            if proc is not None:
                raise InterruptedError('Supervisor interrupted')

        try:
            for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
                saved[sig] = signal.signal(sig, abort)
            cmd, env = _launch_args(model, base, _check_idle(port))
            alias = Path(short) / 't'
            alias.symlink_to(env['TMPDIR'], target_is_directory=True)
            env['TMPDIR'] = str(alias)
            if interrupted:
                raise InterruptedError('Supervisor interrupted')
            proc = sp.Popen(cmd, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE,
                            stderr=sp.STDOUT, start_new_session=True, umask=0o077)
            if interrupted:
                raise InterruptedError('Supervisor interrupted')
            _record(base, 'start', pid=proc.pid, gpu=2, cmd=cmd)
            ready, done = threading.Event(), threading.Event()
            startup = deque(maxlen=24)
            thread = threading.Thread(target=_drain, args=(proc.stdout, ready, done, startup), daemon=True)
            thread.start()
            if not ready.wait(540) or done.is_set() or proc.poll() is not None:
                # No probe or inference can have been sent by this supervisor.
                if startup:
                    with (base / 'startup-error.log').open('xb') as f:
                        f.write(b''.join(startup))
                raise RuntimeError('P5.M server unavailable at startup')
            if not any(c.status == 'LISTEN' and c.laddr == (HOST, port)
                       for c in psutil.Process(proc.pid).net_connections(kind='tcp')):
                raise RuntimeError('P5.M server does not own its listener')
            _record(base, 'ready', pid=proc.pid, port=port)
            yield proc.pid, port
        finally:
            try:
                for sig in saved:
                    signal.signal(sig, signal.SIG_IGN)
                if proc is not None:
                    _stop(proc)
                    if thread is not None and thread.ident is not None:
                        thread.join(timeout=5)
                    if thread is None or not thread.is_alive():
                        proc.stdout.close()
                    _record(base, 'stop', exit=proc.returncode)
            finally:
                for sig, handler in saved.items():
                    signal.signal(sig, handler)
