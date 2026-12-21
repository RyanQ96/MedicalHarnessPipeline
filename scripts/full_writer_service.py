"""One managed lifetime for two private generation servers and the original upstream CLI."""
import os
from pathlib import Path
import re
import signal
import socket
import subprocess as sp
import sys
import tempfile
from threading import Event, Thread
from time import monotonic, time
from unittest.mock import patch

import psutil
from scripts import p5m_serve as base
from scripts.full_writer_inputs import HERE, MAIN, DATA, ENV, PORTS, GPT, QWEN
from scripts.p5_blind import line, require, seal

LIVE = DATA / "original"
FRACTION = {QWEN: "0.52", GPT: "0.64"}
GIB = 1024  # nvidia-smi reports MiB
ENTRY = 170 * GIB
AFTER_Q = 76 * GIB
AFTER_G = 30 * GIB
FLOOR = 12 * GIB
SECONDS = 4 * 3600
RESERVE = 240
OOM = re.compile(rb"\boom\b|out[\s_-]*of[\s_-]*memory|CUBLAS_STATUS_ALLOC_FAILED|CUDA_ERROR_OUT_OF_MEMORY", re.I)


def allocation(model, folder, uuid):
    with patch.object(base, "PORTS", PORTS):
        args, env = base._launch_args(model, folder, uuid)
    args[args.index("--mem-fraction-static")+1] = FRACTION[model]
    args += ["--max-total-tokens","98304","--chunked-prefill-size","4096"]
    if model == QWEN:
        args += ["--max-mamba-cache-size","64"]
    return args, env


def measure():
    def query(key):
        return sp.check_output(["nvidia-smi","-i","2","--query-"+key,
                                "--format=csv,noheader,nounits"], text=True, timeout=4).strip()
    uuid, total, free = query("gpu=uuid,memory.total,memory.free").split(",")
    pids = [int(p) for p in query("compute-apps=pid").splitlines()]
    return dict(uuid=uuid.strip(), total=int(total), free=int(free), pids=sorted(pids))


def verify(sample, uuid, minimum, owned):
    require(sample["uuid"] == uuid, "Changed device")
    require(set(sample["pids"]) <= owned, "Unowned compute process")
    require(sample["free"] >= minimum, "Insufficient GPU headroom")


def listener(pid, port):
    return any(c.status=="LISTEN" and c.laddr==(base.HOST, port)
               for c in psutil.Process(pid).net_connections(kind="tcp"))


def watch(pipe, ready, oom):
    for raw in iter(lambda:pipe.readline(8192), b""):
        low = raw.lower()
        if OOM.search(raw):
            oom.set()
        if b"server is fired up" in low or b"server is ready to serve" in low:
            ready.set()


def client_env(uuid, temp):
    env = {k:os.environ[k] for k in ("PATH","LANG","LC_ALL","LD_LIBRARY_PATH","CONDA_PREFIX",
                                      "CUDA_HOME","CUDA_PATH") if k in os.environ}
    env.update(PYTHONPATH=f"{MAIN}:{MAIN}/.venv/lib/python3.12/site-packages",
               HOME=str(temp), TMPDIR=str(temp), XDG_CACHE_HOME=str(temp), GIT_OPTIONAL_LOCKS="0",
               CUDA_VISIBLE_DEVICES=uuid, PYTHONDONTWRITEBYTECODE="1", NO_PROXY="127.0.0.1,localhost",
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
               OMP_NUM_THREADS="4", MKL_NUM_THREADS="4", RAYON_NUM_THREADS="4", TOKENIZERS_PARALLELISM="false")
    return env


class Batch:
    def __init__(self, uuid, cutoff):
        self.uuid, self.cutoff = uuid, cutoff
        self.oom = Event()
        self.jobs, self.servers = [], []
        self.log = (LIVE/"memory.jsonl").open("x", buffering=1)

    def guard(self, stage, minimum=FLOOR):
        require(monotonic() < self.cutoff, "Wall time exhausted")
        require(not self.oom.is_set(), "Out of memory")
        require(not (LIVE/"attempts/fatal.json").exists(), "Meter stopped")
        reading = measure()
        owned = set()
        for child, _ in self.jobs:
            require(child.poll() is None, "Worker exited")
            owned.add(child.pid)
            owned.update(p.pid for p in psutil.Process(child.pid).children(recursive=True))
        self.log.write(line(dict(stage=stage, time=time(), **reading))+"\n")
        verify(reading,self.uuid,minimum,owned)
        for pid, port in self.servers:
            require(listener(pid,port), "Lost service ownership")
        tmp = LIVE/"heartbeat.tmp"
        tmp.write_text(str(monotonic()))
        tmp.replace(LIVE/"heartbeat")
        return reading

    def launch(self, args, env, folder):
        child = sp.Popen(args, cwd=MAIN, env=env, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT,
                         start_new_session=True, umask=0o077)
        ready = Event()
        thread = Thread(target=watch,args=(child.stdout,ready,self.oom),daemon=True)
        self.jobs.append((child,thread))
        thread.start()
        seal(folder/"launch.json", dict(pid=child.pid, args=args, at=time()))
        return child, ready

    def serve(self, model, temp):
        first = model == QWEN
        stage = "qwen" if first else "gpt"
        folder = LIVE/stage
        folder.mkdir()
        args, env = allocation(model,folder,self.uuid)
        short = Path(temp)/stage
        short.symlink_to(env["TMPDIR"],target_is_directory=True)
        env["TMPDIR"] = str(short)
        port = PORTS[model]
        for number in (port,port+100):
            with socket.socket() as sock:
                sock.bind((base.HOST,number))
        self.guard(stage+"_before", ENTRY if first else AFTER_Q)
        child, ready = self.launch(args, env, folder)
        deadline = monotonic()+600
        while not ready.wait(2):
            self.guard(stage+"_startup")
            require(monotonic()<deadline,"Server startup timeout")
        self.servers.append((child.pid,port))
        snap = self.guard(stage+"_ready", AFTER_Q if first else AFTER_G)
        seal(folder/"ready.json", dict(pid=child.pid,port=port,sample=snap,at=time()))
        print(stage,"ready, free MiB",snap["free"],flush=True)

    def cli(self, temp):
        lease = dict(main=str(MAIN), supervisor=os.getpid(), uuid=self.uuid,
                     cutoff=self.cutoff, servers=self.servers)
        seal(LIVE/"lease.json",lease)
        self.guard("pre_cli",AFTER_G)
        child,_ = self.launch([sys.executable,"-uB",str(HERE/"scripts/full_writer_cli.py"),str(LIVE)],
                              client_env(self.uuid,temp),LIVE)
        while True:
            try:
                returncode = child.wait(timeout=2)
            except sp.TimeoutExpired:
                try:
                    self.guard("upstream")
                except (ValueError,psutil.NoSuchProcess) as exc:
                    if child.poll()==0 and str(exc)=="Worker exited":
                        break
                    raise
            else:
                require(returncode==0,"Original CLI failed")
                break
        require(not self.oom.is_set() and not (LIVE/"attempts/fatal.json").exists(), "Failed CLI")
        seal(LIVE/"cli_done.json",dict(at=time()))

    def close(self):
        (LIVE/"stop").touch()
        errors = []
        for child,thread in reversed(self.jobs):
            try:
                base._stop(child)
                thread.join(timeout=3)
                if not thread.is_alive():
                    child.stdout.close()
            except Exception as exc:
                errors.append(type(exc).__name__)
        self.log.close()
        require(not errors, "Check owned processes after shutdown")


def empty_ports():
    for model_port in PORTS.values():
        for port in (model_port,model_port+100):
            for flag,family,host in (("-4",socket.AF_INET,"127.0.0.1"),("-6",socket.AF_INET6,"::1")):
                raw=sp.check_output(["ss",flag,"-Htanup",f"( sport = :{port} or dport = :{port} )"],timeout=10)
                require(not raw.strip(), "Busy service port")
                with socket.socket(family,socket.SOCK_STREAM) as probe:
                    probe.bind((host,port))


def dispatch():
    require(Path(sys.executable)==MAIN/".venv/bin/python","Unexpected interpreter")
    start = time()
    clock = monotonic()
    cutoff = clock + SECONDS - RESERVE
    empty_ports()
    uuid = base._check_idle(PORTS[QWEN])
    require(uuid == "GPU-a46a2191-81d1-e825-0f8d-5c74a20b9795", "Wrong GPU2 UUID")
    require(uuid == base._check_idle(PORTS[GPT]), "Card changed")
    verify(measure(),uuid,ENTRY,set())
    LIVE.mkdir(mode=0o700)
    seal(LIVE/"start.lock",dict(at=start,uuid=uuid,cutoff=cutoff))
    batch = Batch(uuid,cutoff)
    def interrupt(sig, frame):
        raise InterruptedError("Interrupted batch")
    saved = {s:signal.signal(s,interrupt) for s in (signal.SIGHUP,signal.SIGINT,signal.SIGTERM)}
    try:
        with tempfile.TemporaryDirectory(prefix="fw-",dir="/tmp") as tmp:
            try:
                batch.serve(QWEN,tmp)
                batch.serve(GPT,tmp)
                batch.cli(tmp)
            finally:
                for sig in saved:
                    signal.signal(sig,signal.SIG_IGN)
                batch.close()
    except BaseException as exc:
        seal(LIVE/"failure.json",dict(at=time(),error=type(exc).__name__,
                                      reason=str(exc)[:120] if type(exc) is ValueError else "interrupted or failed"))
        raise
    finally:
        for sig, handler in saved.items():
            signal.signal(sig,handler)
        seal(LIVE/"closed.json", dict(start=start,elapsed=monotonic()-clock,
                                      processes=[(p.pid,p.returncode) for p,_ in batch.jobs]))
