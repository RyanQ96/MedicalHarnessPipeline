"""One bounded synthetic batch. No live option, input-path option, network backend or fallback."""

import time

T0 = time.monotonic_ns()
import argparse
import os
from pathlib import Path
import select
import subprocess
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c


def events(m, proc):
    pending = b""
    while True:
        left = (m.expires - time.monotonic_ns()) / c.NS
        c.need(left > 0 and select.select([proc.stdout], [], [], left)[0], "deadline")
        block = os.read(proc.stdout.fileno(), 8192)
        if not block:
            c.need(not pending, "partial_frame")
            return
        pending += block
        c.need(len(pending) <= 8192 and pending.count(b"\n") <= 1, "frame_bounds")
        if pending.endswith(b"\n"):
            frame = c.parse(pending)
            pending = b""
            yield frame


def once(m):
    import receiver

    runs = c.HERE / ".runs"
    runs.mkdir(mode=0o700, exist_ok=True)
    c.need(
        runs.resolve() == runs
        and runs.stat().st_uid == os.getuid()
        and not runs.stat().st_mode & 0o077,
        "private_root",
    )
    out = runs / m.run
    out.mkdir(mode=0o700, exist_ok=False)
    msha = c.seal(out / "manifest.json", m.spec())
    auth = c.Authority(m)
    seq = 0
    proc = None
    rc = None
    start_ns = time.monotonic_ns()
    problems = []

    def fail(code):
        if auth.first is None:
            auth.first = code
        problems.append(code)

    try:
        with (out / "permits.jsonl").open("xb", buffering=0) as journal:
            c.need(
                m.code == c.source_pin() and time.monotonic_ns() < m.expires, "expired_or_changed"
            )
            env = dict(
                CUDA_VISIBLE_DEVICES="",
                HF_HUB_OFFLINE="1",
                TRANSFORMERS_OFFLINE="1",
                HF_HUB_DISABLE_TELEMETRY="1",
                DO_NOT_TRACK="1",
                TOKENIZERS_PARALLELISM="false",
                OMP_NUM_THREADS="1",
                LANG="C.UTF-8",
                HOME=str(out),
                PATH="/usr/bin:/bin",
            )
            proc = subprocess.Popen(
                [sys.executable, "-IBu", str(c.HERE / "worker.py")],
                cwd=out,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
            greeting = (
                c.encode(dict(manifest=m.spec(), parent=os.getpid(), manifest_sha=msha)) + b"\n"
            )
            c.need(proc.stdin.write(greeting) == len(greeting), "handshake")
            for f in events(m, proc):
                now = time.monotonic_ns()
                ok = False
                try:
                    c.need(c.integer(f["seq"]) and f["seq"] == seq, "sequence")
                    auth.check(f, now)
                    ok = True
                except BaseException as e:
                    fail(str(e) if type(e) is c.Error else type(e).__name__)
                # A journaled permit is a reservation, not proof of transmission. Never refund on loss.
                row = c.encode(dict(frame=f, at_ns=now, accepted=ok, first=auth.first)) + b"\n"
                c.need(journal.write(row) == len(row), "journal")
                os.fsync(journal.fileno())
                ack = c.encode(dict(seq=seq, grant=c.pin(f) if ok else None)) + b"\n"
                c.need(time.monotonic_ns() < m.expires, "deadline")
                c.need(proc.stdin.write(ack) == len(ack), "ack")
                seq += 1
            rc = proc.wait(timeout=max(0.001, (m.expires - time.monotonic_ns()) / c.NS))
            if rc != 0:
                fail("child_exit")
            if auth.active:
                fail("open_grant")
            if time.monotonic_ns() >= m.expires:
                fail("deadline")
    except BaseException as e:
        fail(
            "deadline"
            if isinstance(e, subprocess.TimeoutExpired)
            else str(e) if type(e) is c.Error else type(e).__name__
        )
    finally:
        if proc is not None:
            # This is only the private CPU child. No service is created or signalled here.
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            rc = proc.returncode
            for pipe in (proc.stdin, proc.stdout):
                pipe.close()
    parent = dict(
        manifest_sha=msha,
        run=m.run,
        start_ns=start_ns,
        exit_ns=time.monotonic_ns(),
        first=auth.first,
        problems=problems,
        rc=rc,
        granted=len(auth.grants),
        reserved=auth.reserved,
        closed=len(auth.finished),
        peak=auth.peak,
        unknown_grants=sorted(auth.active.values()),
        journal_sha=c.sha((out / "permits.jsonl").read_bytes()),
    )
    parent_sha = c.seal(out / "parent.json", parent)
    report = receiver.inspect(out, msha, parent_sha)
    report["receipt_ns"] = time.monotonic_ns()
    if report["receipt_ns"] >= m.expires:
        report["cpu_complete"] = False
        report["problems"].append("receipt_deadline")
    receipt_sha = c.seal(out / "result.json", report)
    return out, dict(
        run=m.run,
        manifest_sha=msha,
        parent_sha=parent_sha,
        result_sha=receipt_sha,
        n=m.n,
        cpu_complete=report["cpu_complete"],
        inventory_complete=report["inventory_complete"],
        first=report["first"],
        problems=report["problems"],
        valid=report["valid"],
        wall_s=report["wall_s"],
        service_measured=False,
        within_60s=False,
    )


def main():
    c.local_only()
    ap = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    ap.add_argument("--n", type=int, required=True)
    ap.add_argument("--deadline", type=int, default=120)
    ap.add_argument("--toy-fault", choices=c.FAULTS, default="none")
    args = ap.parse_args()
    m = c.Manifest(
        uuid.uuid4().hex, T0, args.deadline, c.pairs(args.n), c.source_pin(), args.toy_fault
    )
    _, summary = once(m)
    print(c.encode(summary).decode())
    return 0 if summary["cpu_complete"] else 2


if __name__ == "__main__":
    sys.exit(main())
