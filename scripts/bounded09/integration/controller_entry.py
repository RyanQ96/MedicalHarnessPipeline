"""Single-owner controller. Library only. No live grant source is installed."""

import contextlib
import os
from pathlib import Path
import select
import signal
import subprocess as sp
import time
import boundary as b
from boundary import c, policy09 as p
import runtime as rt
from transport import Book, check_clock
import reconcile


def checked(r):
    check_clock(r.m)
    r.s.check_stop()
    r.old.check_stop(r)


def inspect(r, worker, ready):
    checked(r)
    r.physical.check("running")
    r.old.inspect_cards(r, worker, ready)
    checked(r)


def preack(r, book, f):
    if f["op"] == "incomplete":
        book.accept(f)  # terminal; retain actual usage even after a shared denial
    checked(r)
    op = f["op"]
    book.accept(f)
    if op in ("ready", "permit", "end"):
        inspect(r, r.worker, True)
    if op == "permit":
        t = f["item"]
        name = r.batch / "public" / f"{t['index']:05}.request"
        size, sha, raw = p.bounded(name, 131072, True)
        c.need(
            size == f["length"]
            and sha == t["request"]
            and r.f.route(c.parse(raw)) == "fast_" + t["stage"],
            "archive_binding",
        )
    if op == "complete":
        c.need(
            p.bounded(r.batch / "public" / f"{f['item']['index']:05}.json", 8388608)[1]
            == f["value"],
            "public_value",
        )
    if op == "end":
        c.need(p.bounded(r.s.out / "worker.json", 65536)[1] == f["worker_sha"], "worker_seal")
    checked(r)


def pump(r, book, log):
    w = r.worker
    pending = b""
    last = time.monotonic()
    while not book.end:
        remaining = (r.m.expires - time.monotonic_ns()) / c.NS
        c.need(remaining > 0, "deadline")
        readable = select.select([w.stdout], [], [], min(1.0, remaining))[0]
        if not readable:
            inspect(r, w, book.ready)
            last = time.monotonic()
            continue
        block = os.read(w.stdout.fileno(), 4097)
        c.need(block, "worker_eof")
        pending += block
        c.need(len(pending) <= 4096 and pending.count(b"\n") <= 1, "control_bounds")
        if not pending.endswith(b"\n"):
            checked(r)
            continue
        f = c.parse(pending)
        pending = b""
        try:
            preack(r, book, f)
            if f["op"] in ("ready", "permit", "end"):
                last = time.monotonic()
            elif time.monotonic() - last >= 1:
                inspect(r, w, book.ready)
                last = time.monotonic()
            witness = b.digest(r.s.verify("authorize_" + f["op"], r.m.scope))
        except BaseException as e:
            r.interlock.trip("pre_ack", e)
            r.s.trip("pre_ack")
            log.write(
                c.encode(
                    dict(
                        rejected_digest=c.pin(f),
                        at_ns=time.monotonic_ns(),
                        decision="deny",
                        first=book.first or type(e).__name__,
                    )
                )
                + b"\n"
            )
            log.sync()
            raise
        row = dict(
            frame=f,
            at_ns=time.monotonic_ns(),
            decision="reserved",
            witness=witness,
            samples=len(r.samples),
        )
        log.write(c.encode(row) + b"\n")
        log.sync()
        checked(r)
        ack = c.pin(f).encode() + b"\n"
        c.need(w.stdin.write(ack) == len(ack), "lost_ack")
    c.need(
        w.wait(timeout=min(60, max(0.001, (r.m.expires - time.monotonic_ns()) / c.NS))) == 0,
        "worker_exit",
    )
    c.need(
        select.select([w.stdout], [], [], 0)[0] and os.read(w.stdout.fileno(), 1) == b"",
        "control_tail",
    )
    checked(r)


def spawn(r, book):
    b.require_issued(r.s, "controller")
    checked(r)
    scratch = r.s.out / "scratch"
    scratch.mkdir(mode=0o700)
    v = r.f.V
    env = dict(
        PATH=str(v.parent) + ":/usr/local/bin:/usr/bin:/bin",
        LANG="C.UTF-8",
        HOME=str(r.f.H),
        CUDA_VISIBLE_DEVICES="",
        HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TRANSFORMERS_OFFLINE="1",
        DO_NOT_TRACK="1",
        TOKENIZERS_PARALLELISM="false",
        HF_HOME=str(scratch / "hf"),
        TMPDIR=str(scratch),
        XDG_CACHE_HOME=str(scratch / "cache"),
        TORCH_HOME=str(scratch / "torch"),
        OMP_NUM_THREADS="4",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        NO_PROXY="127.0.0.1,localhost",
    )
    fd = r.s.child_handle()
    env["BOUND_HANDLE_FD"] = str(fd)
    env["STOP_FDS"] = ",".join(map(str, r.s.stop.fd))
    c.need(fd > 2 and r.guard.idle(1) == r.med.uid, "worker_identity")
    checked(r)
    with r.store.writer("journal.jsonl") as log:
        r.worker = sp.Popen(
            [
                str(v),
                "-IB",
                "-X",
                "pycache_prefix=" + str(scratch / "pyc"),
                str(b.HERE / "worker_entry.py"),
            ],
            env=env,
            cwd=c.ROOT,
            start_new_session=True,
            pass_fds=(fd, *r.s.stop.fd),
            stdin=sp.PIPE,
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
            bufsize=0,
        )
        w = r.worker
        r.child_proc = r.guard.psutil.Process(w.pid)
        r.child_born = r.child_proc.create_time()
        r.s.bind_worker(w.pid, r.child_born, r.med.uid)
        inspect(r, w, False)
        hello = c.encode(dict(scope=r.m.scope, uid=r.med.uid)) + b"\n"
        c.need(w.stdin.write(hello) == len(hello), "handshake")
        pump(r, book, log)


def tracking(d):
    # 09c's empty list is not an observation if native_drain did not return.
    rows = [e for e in d["events"] if e["event"] == "tracked_remaining"]
    observed = (
        len(rows) == 1
        and not any(e[0] == "native_drain" for e in d["failures"])
        and any(e["event"] == "leader_reaped" and e.get("rc") == 0 for e in d["events"])
    )
    if not observed:
        for row in rows:
            row["count"] = None
        d["leader_drain_ok"] = False
    d["tracked_remaining"] = rows[0]["count"] if observed else None
    return d


def idle_once(r, card, closed):
    key = "idle" + str(card.i)
    card.guard_lock()
    try:
        uid = r.guard.idle(card.i)
        c.need(uid == card.uid, "wrong_idle_owner")
        closed[key] = {"matched": True}
    except BaseException as e:
        detail = closed[key] = {"matched": False, "used_mib": None, "util_pct": None}
        tb = e.__traceback__
        while tb:
            if tb.tb_frame.f_code is r.guard.idle.__code__:
                v = tb.tb_frame.f_locals
                for name, k in [("mem", "used_mib"), ("util", "util_pct")]:
                    if str(v.get(name, "")).isdigit():
                        detail[k] = int(v[name])
                detail["cc_match"] = v.get("cc") == "8.0"
                detail["uid_match"] = v.get("guid") == card.uid
                break
            tb = tb.tb_next
        raise


def unwind(r, book, normal, fail):
    # Under both original locks. No re-validation or new admissions after a denial.
    closed = {}

    def mandatory(key, fn):
        try:
            return fn()
        except BaseException as e:
            fail(key, e)
            return None

    mandatory("drain_resources", lambda: r.physical.check("drain"))
    rc = closed["worker"] = mandatory("worker_reap", lambda: r.old.reap(r.worker))
    if r.worker is not None and rc != 0:
        fail("worker_exit", c.Error("worker_exit"))
    if normal:
        mandatory("pre_drain_stop", r.s.check_stop)
    settled = (
        normal and rc == 0 and book.end and not book.auth.active and not r.interlock.failed.is_set()
    )
    if r.q.p is None:
        mandatory("original_close", r.q.close)
    elif settled:
        drain = mandatory(
            "09c",
            lambda: tracking(r.shutdown.close_once(r.q, r.markers, r.interlock, drained=True)),
        )
        closed["drain"] = drain
        if not drain or not drain["leader_drain_ok"] or drain["tracked_remaining"] != 0:
            fail("native_drain", c.Error("unverified_drain"))
    else:
        # Never send native leader TERM for unknown inflight work. Preserve the original emergency cleanup.
        closed["fallback"] = mandatory("original_close", r.q.close)
        closed["tracked_remaining"] = None
    if r.q.p is not None and (not r.obs.pipe_end.wait(10) or not r.pipe.eof or r.pipe.first):
        fail("reader", c.Error("pipe_evidence"))
    for card in (r.q, r.med):
        mandatory("first_idle_" + str(card.i), lambda: idle_once(r, card, closed))
    mandatory("weights", r.guard.checkweights)
    return closed


def controller():
    import resources

    origin = time.monotonic_ns()
    s = b.consume_external_approval(origin)
    b.require_issued(s, "controller")
    c.need(s.origin_ns == origin and s.controller == os.getpid(), "controller_binding")
    stop = resources.Stop()
    try:
        return _owned(resources.Bound(s, stop), origin)
    finally:
        stop.close()


def _owned(s, origin):
    b.require_issued(s, "controller")
    r = rt.load(s, "controller")
    rt.prepare(r)
    book = Book(r.m)
    errors = []
    closed = {}
    detail = None

    def fail(phase, e):
        s.trip(phase)
        r.interlock.trip(phase, e)
        errors.append([phase, str(e) if type(e) is c.Error else type(e).__name__])

    def stop(*args):
        s.trip("interrupted")
        raise c.Error("interrupted")

    prior = {k: signal.signal(k, stop) for k in (signal.SIGINT, signal.SIGTERM)}
    try:
        with contextlib.ExitStack() as stack:
            r.q.lock(stack)
            r.med.lock(stack)
            normal = False
            try:
                c.need(r.q.uid != r.med.uid, "same_card")
                r.store.seal(
                    "intake.json",
                    dict(
                        scope=r.m.scope,
                        origin_ns=origin,
                        approval=r.x["approval"],
                        source=b.source_pin(),
                    ),
                )
                rt.boot(r)
                spawn(r, book)
                r.old.inspect_cards(r)
                rt.recheck(r)
                checked(r)
                normal = book.end and not book.auth.active
            except BaseException as e:
                fail("cold_run", e)
            finally:
                # An additional interrupt is latched, not an exception that can skip the next mandatory step.
                for k in prior:
                    signal.signal(k, lambda *_: s.trip("interrupted_cleanup"))
                closed = unwind(r, book, normal, fail)
    except BaseException as e:
        fail("guard_stack", e)
    finally:
        for k, v in prior.items():
            signal.signal(k, v)
    release = None
    incident = False
    try:
        if errors:
            r.store.meter.stop_writes()
            incident = True
        close_sha = r.store.seal(
            "drain.json", dict(scope=r.m.scope, closed=closed, first=r.interlock.first)
        )
        # Must come from outside both locks and this session's own measurements, not an idle retry.
        external = s.independent_release(r.m.scope, close_sha)
        release = b.digest(s.verify_release(external, r.m.scope, close_sha))
        c.need(release == c.sha(external), "independent_release_pin")
    except BaseException as e:
        fail("independent_release", e)
    if not errors:
        try:
            checked(r)
            r.physical.check("receiver")
            detail = reconcile.accept(r, book)
            detail["archive"] = b.digest(s.archive(r.batch, r.m.scope))
            rt.recheck(r)
            checked(r)
        except BaseException as e:
            fail("acceptance", e)
    shared_reason = s.stop.terminal_reason()
    if shared_reason is not None and not errors:
        fail("shared_stop", c.Error("shared_stop"))
    if errors and not incident:
        r.store.meter.stop_writes()
    usage = reconcile.partial(r.batch, book)
    r.store.seal("hardware.json", r.samples)
    result = dict(
        scope=r.m.scope,
        errors=errors,
        first=r.interlock.first,
        shared_first=shared_reason,
        usage=usage,
        counts=book.counts(),
        detail=detail,
        release=release,
        guard_calls=r.interlock.completed,
        elapsed_ns=time.monotonic_ns() - origin,
        pending_independent_acceptance=True,
        promoted=False,
    )
    sha = r.store.seal("final.json", result)
    if not errors:
        r.store.meter.finish()
        r.physical.check("closed")
        r.physical.finish()
    c.need(not errors and release and detail, "rejected")
    checked(r)
    return sha
