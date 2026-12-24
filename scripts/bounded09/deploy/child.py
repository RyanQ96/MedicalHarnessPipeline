"""Private CPU child only: exercise the original worker and V3, without an HTTP stack."""

from pathlib import Path
import os
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy as p
from policy import c
import wire


def meter_writes(m, fault, lock):
    # Scoped to this disposable, CPU-only interpreter. Mediate the pinned runner's
    # pathlib x/xb/w/wb sites (including .part -> final); not a filesystem sandbox.
    meter = p.Meter(m)
    original = Path.open
    out = Path.cwd()

    def storage_failed(reason):
        meter.first = meter.first or reason
        if hasattr(meter, "link"):
            meter.link.denied = True
            meter.link.released.set()

    def charge(name, n):
        try:
            meter.charge(name, n)
        except BaseException:
            storage_failed("storage_failure")
            raise

    class Handle:
        def __init__(self, stream, name):
            self.stream = stream
            self.name = name

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return self.stream.__exit__(*args)

        def flush(self):
            return self.stream.flush()

        def fileno(self):
            return self.stream.fileno()

        def write(self, data):
            size = len(data.encode("utf-8")) if isinstance(data, str) else len(data)
            with lock:
                if fault == "trace" and self.name.startswith("batch/traces/"):
                    storage_failed("trace_quota")
                    raise OSError("trace_quota")
                charge(self.name, size)
            try:
                n = self.stream.write(data)
                c.need(n == len(data), "short_write")
                return n
            except BaseException:
                with lock:
                    storage_failed("storage_failure")
                raise

    def opened(path, mode="r", *args, **kwargs):
        if not any(s in mode for s in "xwa+"):
            return original(path, mode, *args, **kwargs)
        name = path.absolute().relative_to(out).as_posix().removesuffix(".part")
        with lock:
            c.need(
                mode in ("x", "xb", "w", "wb") and name not in meter.charges and not path.exists(),
                "exclusive",
            )
            charge(name, 0)
            try:
                return Handle(original(path, mode.replace("w", "x"), *args, **kwargs), name)
            except BaseException:
                storage_failed("storage_failure")
                raise

    Path.open = opened
    return meter


def main():
    c.local_only()
    import worker

    intent = os.environ["TOY_INTENT"]
    out = Path.cwd()
    c.need(out.parent == p.root(), "child_scope")
    x = p.intake(out.name, intent)
    fault = x["fault"]
    m = c.Manifest.load(c.parse(p.bounded(out / "manifest.json", p.CHUNK, True)[2]))
    c.need(m == p.manifest(x, m.origin_ns), "changed_intent")
    lock = threading.RLock()
    meter = meter_writes(m, fault, lock)

    class Bound(worker.Link):
        def __init__(self, *args):
            super().__init__(*args)
            c.need(self.m == m, "handshake")
            self.lock = lock
            self.local = threading.local()
            self.wire = wire.Wire(m, intent)
            meter.link = self

        def __call__(self, ticket, raw):
            self.local.raw = raw
            return super().__call__(ticket, raw)

        def exchange(self, op, item, **kw):
            with self.lock:
                if self.denied:
                    raise OSError("latched")
                key = item["key"]
                try:
                    if meter.first:
                        raise c.Error("archive_write")
                    frame = dict(
                        op=op,
                        item=item,
                        scope=intent,
                        manifest=self.h,
                        run=m.run,
                        seq=self.ack,
                        **kw
                    )
                    if op == "permit":
                        # This call blocks for a durable parent reservation. No wire events before it.
                        super().exchange(op, item, scope=intent)
                        self.wire.event("permit", key, frame=frame)
                        conn = self.local.conn = object()
                        raw = self.local.raw
                        self.wire.event("connect", key, conn=conn, address=("127.0.0.1", 32571))
                        hdr = wire.header(key, len(raw))
                        if fault == "wire":
                            hdr = hdr[:-2] + b"x-request-id: forged\r\n\r\n"
                        self.wire.event("headers", key, conn=conn, raw=hdr)
                        proof = self.wire.event("body", key, conn=conn, raw=raw)
                        # A separate ACK, not a second reservation. Do not call the toy responder until granted.
                        post = dict(
                            op="post", proof=proof, item=item, scope=intent, seq=self.ack, run=m.run
                        )
                        sys.stdout.buffer.write(c.encode(post) + b"\n")
                        sys.stdout.buffer.flush()
                        if c.parse(sys.stdin.buffer.readline(4097)) != {"post": c.pin(post)}:
                            self.denied = True
                            raise OSError("post_denied")
                    else:
                        super().exchange(op, item, scope=intent, **kw)
                        self.wire.event("complete", key, frame=frame, conn=self.local.conn)
                except BaseException as e:
                    if not self.denied and type(e) is c.Error:
                        # Preserve the earliest local refusal even when Broker catches the exception.
                        try:
                            super().exchange("abort", item, scope=intent, reason=str(e))
                        except BaseException:
                            pass
                    self.denied = True
                    self.released.set()
                    raise OSError("stopped") from None

    worker.Link = Bound
    try:
        worker.run()
    finally:
        if meter.first:
            raise SystemExit(73)


if __name__ == "__main__":
    main()
