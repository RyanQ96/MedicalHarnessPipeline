"""Supervise one S-cap role. No S reruns, synthetic calls, coordinator hooks or daemon."""
import os
import signal
import subprocess as sp
import sys
import threading
import time

import psutil
from scripts.p5cap_run import CAP, RUN, load, save, require, locked, execute
from scripts.p5s_serve import idle, PORTS


def launch(mode, attempt):
    os.umask(0o077)
    cfg = locked()
    require(mode in PORTS and not (RUN / mode).exists(), 'invalid mode or already attempted')
    if mode == 'check':
        require((RUN / 'write/done.json').is_file(), 'write incomplete')
    cmd = cfg['commands'][mode]
    require(cmd[0] == sys.executable and cmd[cmd.index('--host') + 1] == '127.0.0.1', 'command drift')
    base = CAP / 'runtime' / f'{mode}-{attempt}'
    base.mkdir(parents=True, exist_ok=False)
    tmp = CAP / f't{mode[0]}{attempt}'
    tmp.mkdir()
    os.environ.update(HOME=str(base), XDG_CACHE_HOME=str(base/'cache'), HF_HOME=str(base/'hf'),
                      HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                      CUDA_VISIBLE_DEVICES='', PYTHONDONTWRITEBYTECODE='1', TMPDIR=str(tmp),
                      SGLANG_ENABLE_JIT_DEEPGEMM='0', OMP_NUM_THREADS='4', GLOO_SOCKET_IFNAME='lo',
                      NCCL_SOCKET_IFNAME='lo', TORCHINDUCTOR_COMPILE_THREADS='2', NO_PROXY='127.0.0.1,localhost',
                      SGLANG_CACHE_DIR=str(base/'sg-cache'), TRITON_CACHE_DIR=str(base/'triton'),
                      TORCHINDUCTOR_CACHE_DIR=str(base/'inductor'), CUDA_CACHE_PATH=str(base/'cuda-cache'))
    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(cmd[cmd.index('--model-path')+1], local_files_only=True, trust_remote_code=False)
    uuid = idle(cfg['gpu'], PORTS[mode])
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=uuid)
    ready = threading.Event()
    proc = sp.Popen(cmd, env=env, stdout=sp.PIPE, stderr=sp.STDOUT, text=True, errors='replace', bufsize=1)

    def drain():
        with (base/'server.log').open('x') as log:
            for line in proc.stdout:
                log.write(line)
                log.flush()
                if 'server is fired up' in line.lower():
                    ready.set()
        proc.wait()
        ready.set()

    def abort(*_):
        raise InterruptedError('supervisor stopped')

    signal.signal(signal.SIGTERM, abort)
    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    try:
        save(base/'start.json', dict(pid=proc.pid, start=time.time(), command=cmd))
        require(ready.wait(540) and proc.returncode is None, 'startup failed')
        require(any(c.laddr == ('127.0.0.1', PORTS[mode]) and c.status == 'LISTEN'
                    for c in psutil.Process(proc.pid).net_connections(kind='tcp')), 'listener ownership')
        os.environ['P5S_PID'] = str(proc.pid)
        save(base/'ready.json', dict(time=time.time()))
        execute(mode, cfg, tok)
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
        save(base/'stop.json', dict(time=time.time(), exit_code=proc.returncode))


if __name__ == '__main__':
    launch(sys.argv[1], int(sys.argv[2]))
