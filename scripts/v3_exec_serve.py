"""Single owned SGLang subprocess, private local cache, no warmup API requests from runner."""
import os
import signal
import socket
import subprocess as sp
import sys
import threading
import time

import psutil
from scripts.v3_exec import OUT, GPU, PORT, CMD, SNAP, save, locked, check, run


def idle():
    mem, busy, uuid = sp.check_output(['nvidia-smi','-i',str(GPU),
        '--query-gpu=memory.used,utilization.gpu,uuid','--format=csv,noheader,nounits'],text=True).strip().split(', ')
    pids = sp.check_output(['nvidia-smi','-i',str(GPU),'--query-compute-apps=pid','--format=csv,noheader'],text=True)
    check(not pids.strip() and int(mem) < 256 and int(busy) == 0, 'GPU occupied')
    for p in (PORT, PORT+100):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',p))
    return uuid


def serve(attempt):
    os.umask(0o077)
    spec = locked()
    check(CMD[0] == sys.executable and (SNAP/'config.json').is_file(), 'runtime')
    check(not (OUT/'wire').exists() and not (OUT/'pairs').exists(), 'no restart after first attempt')
    base = OUT/'runtime'/str(attempt)
    base.mkdir(parents=True,exist_ok=False)
    tmp = OUT/f't{attempt}'
    tmp.mkdir()
    uuid = idle()
    env = dict(os.environ, HOME=str(base), XDG_CACHE_HOME=str(base/'cache'), HF_HOME=str(base/'hf'),
               HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
               CUDA_VISIBLE_DEVICES=uuid, PYTHONDONTWRITEBYTECODE='1', TMPDIR=str(tmp),
               SGLANG_ENABLE_JIT_DEEPGEMM='0', OMP_NUM_THREADS='4', GLOO_SOCKET_IFNAME='lo',
               NCCL_SOCKET_IFNAME='lo', TORCHINDUCTOR_COMPILE_THREADS='2', NO_PROXY='127.0.0.1,localhost',
               SGLANG_CACHE_DIR=str(base/'sg-cache'), TRITON_CACHE_DIR=str(base/'triton'),
               TORCHINDUCTOR_CACHE_DIR=str(base/'inductor'), CUDA_CACHE_PATH=str(base/'cuda-cache'))
    ready = threading.Event()
    proc = sp.Popen(CMD,env=env,stdout=sp.PIPE,stderr=sp.STDOUT,text=True,errors='replace',bufsize=1)

    def drain():
        with (base/'server.log').open('x') as log:
            for line in proc.stdout:
                if 'server is fired up' in line.lower():
                    ready.set()
                if not ready.is_set():
                    log.write(line)
                    log.flush()
        proc.wait()
        ready.set()

    def stop(*_):
        raise InterruptedError('supervisor stopped')

    signal.signal(signal.SIGTERM,stop)
    thread = threading.Thread(target=drain,daemon=True)
    thread.start()
    try:
        save(base/'start.json',dict(pid=proc.pid, start=time.time(), command=CMD))
        check(ready.wait(540) and proc.returncode is None,'startup failed')
        check(any(c.laddr == ('127.0.0.1',PORT) and c.status == 'LISTEN'
                  for c in psutil.Process(proc.pid).net_connections(kind='tcp')), 'listener ownership')
        save(base/'ready.json',dict(time=time.time()))
        run(spec,proc)
    finally:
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
        save(base/'stop.json',dict(time=time.time(),exit_code=proc.returncode))


if __name__ == '__main__':
    serve(int(sys.argv[1]))
