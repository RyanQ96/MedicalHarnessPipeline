"""Private inherited worker only. No command-line credentials or fallback."""

import os
from pathlib import Path
import re
import stat
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boundary as b
from boundary import c
import runtime as rt
import transport as t


def run(s):
    b.require_issued(s, "worker")
    c.need(
        s.controller == os.getppid() and all(stat.S_ISFIFO(os.fstat(fd).st_mode) for fd in (0, 1)),
        "private_pipes",
    )
    import resources

    s = resources.Bound(s, resources.Stop(tuple(map(int, os.environ["STOP_FDS"].split(",")))))
    channel = os.dup(1)
    os.dup2(2, 1)
    r = None
    obs = None
    try:
        raw = sys.stdin.buffer.readline(256)
        c.need(raw.endswith(b"\n"), "handshake")
        hello = c.parse(raw)
        uid = s.worker_device()
        c.need(
            hello == dict(scope=c.sha(s.record), uid=uid)
            and re.fullmatch(r"GPU-[0-9a-fA-F-]{36}", uid),
            "identity",
        )
        r = rt.load(s, "worker")
        m = r.m
        link = t.Link(m, s.controller, channel, sys.stdin.buffer)
        obs = t.Observe(m, link, r.f.route, r.batch, s, r.store)
        sys.addaudithook(obs.audit)
        b.digest(s.verify("worker_binding", m.scope))
        t.check_clock(m)
        s.check_stop()
        os.environ["CUDA_VISIBLE_DEVICES"] = uid
        import torch

        c.need(
            torch.cuda.device_count() == 1 and torch.cuda.get_device_capability(0) == (8, 0),
            "cuda_binding",
        )
        torch.cuda.set_per_process_memory_fraction(0.13, 0)
        torch.cuda.mem_get_info(0)
        getter = (
            getattr(torch.cuda, "get_per_process_memory_fraction", None)
            or torch.cuda.memory.get_per_process_memory_fraction
        )
        c.need(abs(getter(0) - 0.13) < 1e-6, "allocator_cap")
        link.exchange("ready")
        runner = r.runner
        d = r.dispatch
        client = d.LocalPair(r.cfg, obs.guard)
        c.need(
            type(client) is runner.LocalPair and runner.execute.__globals__ is vars(runner),
            "original_path",
        )
        runner.Broker, runner.PublicArchive = t.instrument(d.Broker, d.PublicArchive, obs)
        original_path = runner.Path
        runner.Path = r.store.paths()
        try:
            obs.check()
            result = runner.execute(
                r.cfg,
                r.pairs,
                r.batch,
                r.limits,
                client,
                origin=m.origin_ns / c.NS,
                runner_start=time.monotonic(),
                external_start=True,
            )
        finally:
            runner.Broker, runner.PublicArchive, runner.Path = (
                d.Broker,
                d.PublicArchive,
                original_path,
            )
        obs.check()
        r.old.verify_imports()
        c.need(
            result == r.metrics.replay(r.batch)
            and result["mode"] == "local_pair"
            and result["clean"]
            and result["valid"] == m.n
            and not obs.w.auth.active,
            "worker_replay",
        )
        total = torch.cuda.get_device_properties(0).total_memory
        peak = torch.cuda.max_memory_reserved(0)
        c.need(0 < peak <= total * 0.13, "worker_peak")
        worker_sha = r.store.seal(
            "worker.json",
            dict(
                scope=m.scope,
                peak=peak,
                total=total,
                allocated=torch.cuda.max_memory_allocated(0),
                posts=len(obs.w.auth.finished),
                spent=obs.w.auth.reserved,
                worker_source=b.digest(s.verify("worker_exit", m.scope)),
            ),
        )
        r.store.meter.finish()
        obs.check()
        link.exchange("end", worker_sha=worker_sha)
    except BaseException as e:
        s.trip(type(e).__name__)
        if r is not None:
            r.store.meter.stop_writes()
            r.store.seal(
                "worker-failure.json",
                dict(scope=r.m.scope, kind=type(e).__name__, first=obs.first if obs else None),
            )
        raise
    finally:
        os.close(channel)
        s.stop.close()


if __name__ == "__main__":
    run(b.redeem_inherited_child())
