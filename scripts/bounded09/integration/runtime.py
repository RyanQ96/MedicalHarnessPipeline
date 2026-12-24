"""Deferred, pin-checked adapters. No legacy module imports at import time."""

import contextlib
import http.client
import importlib.util
import os
from pathlib import Path
import re
import sys
import types
import boundary as b
from boundary import c, policy09 as p
from transport import check_clock


def load(s, role):
    b.require_issued(s, role)
    m, x = b.validate_record(s.record, s.origin_ns)
    check_clock(m)
    b.digest(s.verify("before_imports", m.scope))
    import resources

    resource = resources.attach(s, m, x, role)
    physical = resource.physical
    store = resource.store
    d = Path.home() / "MedHarnessCompute"
    home = d / "fast-launch-09b"
    for root, folder in ((s.out, "fast-bounded-approved"), (s.incident, "fast-bounded-incidents")):
        c.need(root == d / folder / m.run and root.resolve() == root, "exclusive_root")
        if role == "controller":
            root.mkdir(mode=0o700, exist_ok=False)
        c.need(
            root.is_dir() and not root.stat().st_mode & 0o077 and root.stat().st_uid == os.getuid(),
            "private_output",
        )
    c.need(
        sys.flags.isolated
        and not sys.flags.optimize
        and sys.dont_write_bytecode
        and sys.version_info[:3] == (3, 12, 16)
        and c.sha(Path(http.client.__file__).read_bytes()) == b.HTTP
        and p.source() == b.DEPLOY
        and Path.cwd() == c.ROOT,
        "source_binding",
    )
    c.need(
        not any(
            k in sys.modules
            for k in ("freeze", "safe09", "evidence09", "torch", "sglang", "a100_service_guard")
        ),
        "preload",
    )
    for name, key in [
        ("freeze", "09b_freeze"),
        ("safe09", "09b_interlock"),
        ("launch", "09b_launch"),
        ("evidence09", "09b_evidence"),
    ]:
        path = home / (name + ".py")
        c.need(
            path.resolve() == path and c.sha(path.read_bytes()) == p.REQUIRED_SOURCE[key],
            "legacy_pin",
        )
    sys.path.insert(0, str(home))
    import freeze as f

    c.need(
        Path(f.__file__) == home / "freeze.py"
        and f.GUARD == p.REQUIRED_SOURCE["guard"]
        and f.PROBE == b.PROBE
        and f.EAGER == b.EAGER
        and f.CAPS == c.CAP,
        "legacy_contract",
    )
    old = f.module(home / "launch.py", p.REQUIRED_SOURCE["09b_launch"], "pinned_launch09b")
    for mod in ("safe09", "evidence09"):
        c.need(Path(sys.modules[mod].__file__) == home / (mod + ".py"), "legacy_import")
    # Private in-memory module scope. No call to legacy prepare/once/child or old output paths.
    old.T0 = m.origin_ns / c.NS
    old.DEADLINE = m.deadline_s
    old.OUT = s.out
    old.BATCH = s.out / "batch"
    old.W = c.ROOT
    old.environment()
    runner, dispatch, metrics = old.imports()
    c.need(
        dispatch.HTTPConnection is http.client.HTTPConnection
        and c.sha(Path(dispatch.__file__).read_bytes()) == b.DISPATCH
        and runner.Broker is dispatch.Broker
        and runner.PublicArchive is dispatch.PublicArchive,
        "transport_source",
    )
    cfg = b.config(s.read("config"), x["config"])
    pairs = b.validate_input(s.read("input"), m, x["input"])
    limits = runner.limits(**f.limits(4))
    runner.validate(cfg, pairs, limits)
    c.need(dispatch.LocalPair(cfg, old.stop).endpoints == {c.MODEL: (32571, 900)}, "endpoint")
    assets = s.read("assets")
    c.need(c.sha(assets) == x["assets"], "asset_pin")
    return types.SimpleNamespace(
        s=s,
        m=m,
        x=x,
        f=f,
        old=old,
        cfg=cfg,
        pairs=pairs,
        limits=limits,
        runner=runner,
        dispatch=dispatch,
        metrics=metrics,
        assets_raw=assets,
        batch=old.BATCH,
        worker=None,
        samples=[],
        physical=physical,
        store=store,
        resource=resource,
    )


def verify_assets(r):
    b.require_issued(r.s, "controller")
    check_clock(r.m)
    f = r.f
    r.assets = f.inventory(c.ROOT / "data", c.parse(r.assets_raw)["resources"])
    c.need(f.pin(r.assets) == r.x["asset_snapshot"], "payload_changed")
    b.digest(r.s.verify("index_payloads", r.m.scope))


def recheck(r):
    for name, (_, sig) in r.assets.items():
        c.need(r.f.signature(c.ROOT / "data" / name) == sig, "asset_changed")
    return b.digest(r.s.verify("source_assets_resources", r.m.scope))


def prepare(r):
    b.require_issued(r.s, "controller")
    verify_assets(r)
    f = r.f
    old = r.old
    f.read(f.P / "source.sha256", b.SOURCE)
    probe = f.module(f.P / "probe.py", b.PROBE, "pinned_probe09")
    pkg = importlib.util.find_spec("sglang")
    c.need(pkg and pkg.origin, "server_source")
    probe.check_source(Path(pkg.origin).parent)
    f.read(f.D / "a100-models/qwen/config.json", probe.CONFIG_SHA["qwen"])
    check_clock(r.m)
    recheck(r)
    guard = f.module(f.D / "a100_service_guard.py", f.GUARD, "pinned_original_guard")
    shutdown = f.module(
        f.D / "fast-service-09c/shutdown09.py", p.REQUIRED_SOURCE["09c_shutdown"], "pinned_close09c"
    )
    old.verify_imports()
    c.need("torch" not in sys.modules and guard.HOST == "127.0.0.1", "guard")
    r.guard = guard
    r.shutdown = shutdown
    r.markers = shutdown.Markers()
    r.obs = probe.Observer()
    r.interlock = old.Interlock(old.T0)
    r.pipe = r.resource.archive06.Drain(r.resource.plan.limits, r.s.trip)
    original_note = r.markers.note
    import threading

    note_lock = threading.Lock()

    def note(fn, *args, **kwargs):
        with note_lock:
            r.pipe.note(fn, *args, **kwargs)

    class BoundedList(list):
        def append(self, value):
            note(super().append, value)

    r.samples = BoundedList()
    r.obs.decode = BoundedList()
    r.markers.note = lambda *a, **kw: note(original_note, *a, **kw)

    class Qwen(old.guarded_server(guard.Server, r.interlock)):
        def drain(self):
            original = self.p.stdout

            def chunk(n):
                return os.read(original.fileno(), n)

            def read():
                line = r.pipe.readline(chunk)
                if line == b"" and r.pipe.eof:
                    r.markers.eof.set()
                elif re.search(rb"\boom\b|CUBLAS_STATUS_ALLOC_FAILED|CUDA error:", line, re.I):
                    r.obs.failure = "cuda_failure"
                return r.obs.line(r.markers.line(line))

            self.p.stdout = types.SimpleNamespace(readline=read, close=original.close)
            try:
                super().drain()
            except BaseException:
                r.obs.failure = r.obs.failure or "drain_failure"
                r.s.trip("pipe_reader")
            finally:
                try:
                    if not r.pipe.eof:
                        r.pipe.discard(chunk, "observer_exit")
                except BaseException:
                    r.s.trip("observer_exit")
                finally:
                    self.p.stdout = original
                    r.obs.pipe_end.set()

    r.q = Qwen(0)
    r.med = guard.Server(1)
    r.q.args = probe.configure(r.q.args, "qwen", 4)
    c.need(
        r.q.port == 32571
        and r.q.model == c.MODEL
        and f.pin(r.q.args) == b.EAGER
        and r.q.args[r.q.args.index("--max-mamba-cache-size") + 1] == "20"
        and all(
            v in r.q.args for v in ("--disable-decode-cuda-graph", "--disable-prefill-cuda-graph")
        ),
        "argv",
    )


def boot(r):
    b.require_issued(r.s, "controller")
    r.old.check_stop(r)
    recheck(r)
    check_clock(r.m)
    r.physical.check("armed")
    r.s.check_stop()
    with contextlib.redirect_stdout(None):
        boot = r.q.start()
    r.store.seal(
        "boot.json",
        dict(
            scope=r.m.scope,
            at_ns=__import__("time").monotonic_ns(),
            resolved=r.obs.resolved,
            argv=r.f.pin(boot["args"]),
        ),
    )
    c.need(
        r.obs.resolved == [33792, 2048, 4, 32768] and r.f.pin(boot["args"]) == b.EAGER,
        "scheduler_clamp",
    )
    r.old.inspect_cards(r)
