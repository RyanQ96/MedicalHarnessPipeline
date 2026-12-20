"""One private, supervised local SGLang lifecycle. No daemonization or polling."""
import argparse
import os
from pathlib import Path
import secrets
import signal
import socket
import subprocess as sp
import sys
import threading
import time

from scripts.p5s_writer import MODELS, PORTS, OUT, obj, STR, request, save

CACHE = Path('/home/qiurui96/.cache/huggingface/hub')
REV = {'write': '2508b2437e382c605eb0fc52b83f5545960f6b4a', 'check': '6cee5e81ee83917806bbde320786a8fb61efebee'}


def idle(gpu, port):
    info = sp.check_output(['nvidia-smi', '-i', str(gpu), '--query-gpu=memory.used,utilization.gpu,uuid',
                            '--format=csv,noheader,nounits'], text=True).strip()
    mem, utilization, uuid = info.split(', ')
    pids = sp.check_output(['nvidia-smi', '-i', str(gpu), '--query-compute-apps=pid',
                            '--format=csv,noheader'], text=True).strip()
    if pids or int(mem) > 256 or int(utilization) > 1:
        raise RuntimeError('device occupied')
    for p in (port, port + 100):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', p))
    return uuid


def launch(mode, gpu, attempt):
    os.umask(0o077)
    base = OUT / 'runtime' / f'{mode}-{attempt}'
    base.mkdir(parents=True, exist_ok=False)
    port = PORTS[mode]
    model = MODELS[mode]
    snapshot = CACHE / ('models--' + model.replace('/', '--')) / 'snapshots' / REV[mode]
    if not (snapshot / 'config.json').is_file() or not all(p.is_file() for p in snapshot.glob('*.safetensors')):
        raise ValueError('model not cached')
    uuid = idle(gpu, port)
    env = dict(os.environ, HOME=str(base), XDG_CACHE_HOME=str(base / 'cache'), HF_HOME=str(base / 'hf'),
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               SGLANG_ENABLE_JIT_DEEPGEMM='0', CUDA_VISIBLE_DEVICES=uuid, PYTHONDONTWRITEBYTECODE='1',
               OMP_NUM_THREADS='4', GLOO_SOCKET_IFNAME='lo', NCCL_SOCKET_IFNAME='lo',
               TORCHINDUCTOR_COMPILE_THREADS='2', NO_PROXY='127.0.0.1,localhost', TMPDIR=str(base / 'tmp'),
               SGLANG_CACHE_DIR=str(base / 'sg-cache'), TRITON_CACHE_DIR=str(base / 'triton'),
               TORCHINDUCTOR_CACHE_DIR=str(base / 'inductor'), CUDA_CACHE_PATH=str(base / 'cuda-cache'))
    temp = OUT / f't{port}-{attempt}'
    temp.mkdir()
    env['TMPDIR'] = str(temp)  # keep Unix-domain socket names below the platform limit
    cmd = [sys.executable, '-B', '-m', 'sglang.launch_server', '--model-path', str(snapshot),
           '--served-model-name', model, '--host', '127.0.0.1', '--port', str(port),
           '--dist-init-addr', f'127.0.0.1:{port + 100}', '--mem-fraction-static', '0.68',
           '--context-length', '32768', '--max-running-requests', '8', '--cuda-graph-max-bs-decode', '8',
           '--disable-flashinfer-autotune', '--disable-prefill-cuda-graph', '--attention-backend', 'triton',
           '--moe-runner-backend', 'triton', '--constrained-json-disable-any-whitespace']
    if mode == 'check':
        cmd += ['--reasoning-parser', 'gpt-oss']
    ready = threading.Event()
    start = time.time()
    proc = sp.Popen(cmd, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, text=True,
                    errors='replace', bufsize=1)

    def drain():
        with (base / 'server.log').open('x') as log:
            for line in proc.stdout:
                log.write(line)
                log.flush()
                if 'server is fired up' in line.lower() or 'server is ready to serve' in line.lower():
                    ready.set()
        proc.wait()
        ready.set()

    def abort(*_):
        raise InterruptedError('supervisor stopped')

    signal.signal(signal.SIGTERM, abort)
    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    try:
        save(base / 'start.json', dict(start=start, pid=proc.pid, gpu=gpu, cmd=cmd))
        if not ready.wait(540) or proc.returncode is not None:
            raise RuntimeError('startup unavailable')
        import psutil
        owned = any(c.laddr.port == port and c.laddr.ip == '127.0.0.1' and c.status == 'LISTEN'
                    for c in psutil.Process(proc.pid).net_connections(kind='tcp'))
        if not owned:
            raise RuntimeError('no owned localhost listener')
        os.environ['P5S_PID'] = str(proc.pid)
        ping = request(mode, base, 'synthetic', 'Return the supplied word as value in JSON.',
                       {'word': 'ready'}, obj(value=STR))
        if ping != {'value': 'ready'}:
            raise ValueError('synthetic schema preflight failed')
        save(base / 'ready.json', dict(time=time.time(), pid=proc.pid))
        if mode == 'write':
            from scripts.p5s_writer import run
        else:
            from scripts.p5s_verify import run
        run()
        save(base / 'complete.json', dict(time=time.time()))
        # Optional coordinator batch is isolated from S and cannot change its recorded run.
        coord = Path('scripts') / f'p5s_extra_{mode}.py'
        if coord.exists() and any(c.laddr == ('127.0.0.1', port) and c.status == 'LISTEN'
                                  for c in psutil.Process(proc.pid).net_connections(kind='tcp')):
            try:
                with (base / 'extra.log').open('xb') as log:
                    ret = sp.run([sys.executable, '-B', str(coord)], timeout=900,
                                 env=dict(env, no_proxy='127.0.0.1,localhost'), stdout=log, stderr=sp.STDOUT)
                save(base / 'extra.json', dict(exit=ret.returncode, time=time.time()))
            except sp.TimeoutExpired:
                save(base / 'extra.json', dict(timeout=True, time=time.time()))
    finally:
        import psutil
        children = psutil.Process(proc.pid).children(recursive=True) if psutil.pid_exists(proc.pid) else []
        proc.terminate()
        try:
            proc.wait(timeout=45)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()
        for child in children:
            try:
                if child.is_running():
                    child.terminate()
            except psutil.NoSuchProcess:
                pass
        thread.join(timeout=5)
        save(base / 'stop.json', dict(time=time.time(), exit=proc.returncode))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=MODELS)
    parser.add_argument('--gpu', type=int, default=2)
    parser.add_argument('--attempt', type=int, default=1)
    launch(**vars(parser.parse_args()))
