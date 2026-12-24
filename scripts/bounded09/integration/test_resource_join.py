"""Joint 06/09 tests against verified library bytes only. No physical provider."""

import io
import os
from pathlib import Path
import subprocess
import sys
import threading
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_integration as base
import resources
from storage import Store
from boundary import c

arc, phy = resources.libraries()


def limits(**override):
    defaults = {f: 65536 for f in arc.Limits.__annotations__}
    defaults.update(override)
    return arc.Limits(**defaults)


class Joint(unittest.TestCase):
    def dirs(self):
        t = tempfile.TemporaryDirectory(dir=base.b.policy09.root())
        self.addCleanup(t.cleanup)
        out = Path(t.name)
        incident = out / "incident"
        incident.mkdir()
        return out, incident

    def bind(self, *, fault=None, **kw):
        out, inc = self.dirs()
        root = out / "batch"
        root.mkdir()
        f = base.Fixture(base.batch(1), root, fault)
        plan = arc.Plan(f.m.ids, limits(**kw))
        meter = arc.Archive(plan, "worker", f.trip)
        store = f.obs.store = Store(out, meter, f.trip, inc)
        f.archive.root = store.paths()(root / "public")
        return f, store

    def test_real_api_rename_digest_and_durability(self):
        f, store = self.bind()
        f.perform(c.STAGES)
        f.exchange("end", worker_sha="e" * 64)
        self.assertEqual(len(store.meter.finish()), 14)
        self.assertEqual(f.book.counts()["closed"], 7)
        self.assertFalse(any(v.name.endswith(".part") for v in f.archive.root.iterdir()))

    def test_quota_before_post_and_consumed_last_reply(self):
        f, store = self.bind(request=1)
        with self.assertRaises(base.d.Fault):
            f.perform(["plan"])
        self.assertEqual(f.sent, [])
        self.assertTrue(f.stop)
        self.assertEqual(f.broker.inflight[base.d.QWEN], 0)
        store.meter.stop_writes()
        store.seal("worker-failure.json", dict(cause="quota"))
        self.assertTrue((store.incident / "worker-failure.json").exists())
        self.assertFalse((store.root / "worker-failure.json").exists())
        g, s = self.bind(value=1)
        g.perform(["plan"])
        self.assertTrue(g.stop)
        self.assertEqual(g.book.counts()["known_generated"], 3)
        self.assertEqual(len(g.book.counts()["missing_values"]), 1)
        self.assertEqual(g.broker.inflight[base.d.QWEN], 0)

    def test_rejected_final_publish_preserves_usage(self):
        f, store = self.bind()

        def refuse(src, dst):
            raise OSError("refuse_publish")

        from unittest.mock import patch
        import storage

        original = storage.publish

        def one(src, dst):
            if dst.name.endswith(".json"):
                return refuse(src, dst)
            return original(src, dst)

        with patch.object(storage, "publish", one):
            f.perform(["plan"])
        self.assertTrue(f.stop)
        self.assertEqual(f.book.counts()["known_generated"], 3)
        self.assertEqual(len(f.book.counts()["missing_values"]), 1)
        self.assertFalse((f.archive.root / "00001.json").exists())

    def test_swallowed_public_archive_errors(self):
        for suffix in ("request", "json"):
            f, store = self.bind(fault=suffix)
            if suffix == "request":
                with self.assertRaises(base.d.Fault):
                    f.perform(["plan"])
                self.assertEqual(f.sent, [])
            else:
                f.perform(["plan"])
                self.assertEqual(len(f.book.counts()["missing_values"]), 1)
            self.assertTrue(f.stop)
            self.assertFalse((f.archive.root / ("00001." + suffix)).exists())

    def test_no_provider_before_write(self):
        out, inc = self.dirs()
        m = base.batch(60)
        l = limits()
        plan = arc.Plan(m.ids, l)
        seen = []
        self.assertEqual((plan.need()[1], plan.need(True)[1]), (915, 7))
        self.assertEqual(plan.rules["journal.jsonl"].records, 1683)
        gate = phy.Boundary(plan, c.sha(b"no-provider"), seen.append)
        with self.assertRaisesRegex(arc.Refused, "missing_resource_provider"):
            gate.check("preflight")
        self.assertEqual(seen, ["missing_resource_provider"])
        self.assertEqual(list(out.iterdir()), [inc])

    def test_budget_and_evidence_boundaries_are_vetoes_only(self):
        # Direct negative tests of the pure validator, never passed to an issuer/session/controller.
        plan = arc.Plan(("tile",), limits())
        scope = c.sha(b"fixture")
        sched = phy.schedule(plan)

        def pin(s):
            return c.sha(s.encode())

        class Vectors:
            def __init__(self):
                self.seq = 0
                self.peak = 100
                self.current = 80
                self.label = "a"

            def now_ns(self):
                return 1000 if self.label == "stale" else 900 + self.seq

            def observe(self, scope, phase):
                self.seq += 1
                disks = tuple(
                    phy.Disk(
                        domain,
                        pin("alloc" + domain),
                        pin("pool" + domain),
                        2**30,
                        10000,
                        4096,
                        4096,
                        2**28,
                        2**28,
                        0,
                        1000,
                        1000,
                        0,
                        0,
                    )
                    for domain in phy.DOMAINS
                )
                mem = phy.Memory(
                    pin("m"), 1000, 900, 100, 50, self.current, self.peak, 15, 12, 0, 0, 0
                )
                cards = (
                    tuple(phy.Card(i, pin(str(i)), 81000, 80000) for i in (0, 1))
                    if phase in ("armed", "running", "drain")
                    else ()
                )
                return phy.Observation(
                    scope,
                    phase,
                    sched,
                    pin("scope"),
                    pin(self.label),
                    self.seq,
                    900 + self.seq,
                    1100,
                    disks,
                    mem,
                    cards,
                )

        stale = Vectors()
        stale.label = "stale"
        g = phy.Boundary(plan, scope, lambda _: None, provider=stale)
        g.check("preflight")
        stale.label = "b"
        with self.assertRaisesRegex(arc.Refused, "stale"):
            g.check("armed")
        for case in ("budget_plus_one", "peak_after_fall", "reused_evidence"):
            with self.subTest(case=case):
                v = Vectors()
                seen = []
                gate = phy.Boundary(plan, scope, seen.append, provider=v)
                gate.check("preflight")
                v.label = "b"
                gate.check("armed")
                v.label = "c"
                if case == "budget_plus_one":
                    v.current = v.peak = 101
                elif case == "peak_after_fall":
                    v.current = 60
                    v.peak = 101
                else:
                    v.label = "a"
                why = "evidence_reuse" if case == "reused_evidence" else "aggregate_memory"
                with self.assertRaisesRegex(arc.Refused, why):
                    gate.check("running")
                first = gate.first
                seq = v.seq
                with self.assertRaises(arc.Refused):
                    gate.check("running")
                self.assertEqual(v.seq, seq)
                self.assertEqual(seen, [first])
                self.assertIsNotNone(first)

    def test_limited_pipe_consumes_to_true_eof(self):
        first = []
        drain = arc.Drain(limits(pipe_line=8, pipe_total=64), first.append)
        read = io.BytesIO(b"green\n" + b"q" * 31 + b"\nend\n").read
        self.assertEqual(drain.readline(read), b"green\n")
        with self.assertRaises(arc.Refused):
            drain.readline(read)
        self.assertTrue(drain.eof)
        self.assertEqual(first, ["pipe_line"])

    def test_runtime_limit_is_terminal_even_if_read_failed(self):
        first = []
        drain = arc.Drain(limits(), first.append)

        def failed(_):
            raise OSError("sink")

        with self.assertRaises(arc.Refused):
            drain.readline(failed)
        self.assertFalse(drain.eof)
        self.assertEqual(first, ["pipe_io"])

    def test_child_quota_trips_parent_between_header_and_body(self):
        f, store = self.bind()
        stop = resources.Stop()
        self.addCleanup(stop.close)
        f.obs.session = resources.Bound(f, stop)
        header = threading.Event()
        done = threading.Event()
        errors = []
        # Real CPython HTTPConnection.send has already serialized headers; no body may follow a shared stop.
        original = f.connection

        def paused():
            class Capture(original()):
                def connect(self):
                    super().connect()
                    send = self.sock.sendall

                    def hold(raw):
                        send(raw)
                        header.set()
                        assert done.wait(15)

                    self.sock.sendall = hold

            return Capture

        f.connection = paused

        def lane():
            try:
                f.perform(["plan"])
            except base.d.Fault:
                errors.append("stopped")

        th = threading.Thread(target=lane)
        th.start()
        try:
            self.assertTrue(header.wait(5))
            # A *different interpreter* consumes the real 06 charge path. No global patch or live issuer.
            code = """import sys
sys.path.insert(0,sys.argv[1]);import resources
resources.c.local_only()
a,_=resources.libraries();stop=resources.Stop(tuple(map(int,sys.argv[2:])))
m=a.Archive(a.Plan(('tile_0',),a.Limits(**{k:8192 for k in a.Limits.__annotations__})),'worker',stop.trip)
m.begin('batch/traces/tile_0.json')
try:m.charge('batch/traces/tile_0.json',8193)
except a.Refused:assert m.first=='write_budget'
else:raise AssertionError('no refusal')
stop.close()"""
            subprocess.run(
                [sys.executable, "-IB", "-c", code, str(base.b.HERE), *map(str, stop.fd)],
                pass_fds=stop.fd,
                timeout=10,
                check=True,
            )
            with self.assertRaises(c.Error):
                stop.check_stop()
        finally:
            done.set()
            th.join(10)
        self.assertFalse(th.is_alive())
        self.assertEqual(errors, ["stopped"])
        self.assertEqual(len(f.sent), 1)
        self.assertEqual(f.events, ["ready", "permit", "headers"])
        self.assertIsNone(f.book.counts()["generated"])

    def test_concurrent_quota_refusal_preserves_incident(self):
        out, inc = self.dirs()
        stop = resources.Stop()
        self.addCleanup(stop.close)
        plan = arc.Plan(["tile_0"], limits(trace=5))
        meter = arc.Archive(plan, "worker", stop.trip)
        store = Store(out, meter, stop.trip, inc)
        (out / "batch/traces").mkdir(parents=True)
        with self.assertRaises(Exception):
            with store.writer("batch/traces/tile_0.json") as stream:
                stream.write("量量")
        self.assertEqual((out / "batch/traces/tile_0.json").stat().st_size, 0)
        with self.assertRaises(c.Error):
            stop.check_stop()
        meter.stop_writes()
        store.seal("worker-failure.json", {"failed": "quota"})
        with self.assertRaises(arc.Refused):
            meter.finish()


if __name__ == "__main__":
    unittest.main()
