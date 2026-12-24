"""Offline branch tests. Never execute controller(), worker entry, original guard or any provider."""

from pathlib import Path
import http.client
import io
import os
import sys
import time
import tempfile
import unittest
import uuid
from unittest.mock import patch
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent))
import boundary as b
from boundary import c

c.local_only()
import controller_entry as owner
import transport as tr
import reconcile
from scripts.batch04 import dispatch as d, runner


CURRENT = None


def audit(e, args):
    if e == "http.client.send":
        if CURRENT is None:
            raise AssertionError("unexpected_http")
        CURRENT.audit(e, args)


sys.addaudithook(audit)


def batch(n):
    return b.Batch(
        uuid.uuid4().hex,
        time.monotonic_ns(),
        120,
        tuple("tile_" + str(i) for i in range(n)),
        "a" * 64,
    )


class Fixture:
    """Test-only byte sink + control frame peer. Not a Session or a source of hardware evidence."""

    def __init__(self, m, root, fault):
        self.root = root
        self.m = m
        self.book = tr.Book(m)
        self.fault = fault
        self.stop = None
        self.events = []
        self.sent = []
        self.obs = tr.Observe(
            m,
            self,
            lambda body: "fast_" + list(c.CAP)[list(c.CAP.values()).index(body["max_tokens"])],
            root,
            self,
            self,
        )
        cfg = c.config()
        cfg["llm"]["base_url"] = "http://127.0.0.1:32571"
        client = d.LocalPair(cfg, self.obs.guard)
        B, A = tr.instrument(d.Broker, d.PublicArchive, self.obs)
        self.archive = A(root)
        self.log = io.StringIO()
        self.broker = B(
            client,
            self.log,
            runner.limits(workers=6, qwen=4, verifier=1, queue=32, wait_s=900, budget=7),
            time.monotonic(),
            "qwen",
            self.archive,
        )
        self.exchange("ready")

    def ready(self, name):
        assert (self.root.parent / name).is_file()

    def check_stop(self):
        c.need(self.stop is None, "latched")

    def trip(self, why):
        self.stop = self.stop or why

    def exchange(self, op, **fields):
        assert not self.broker.cv._is_owned(), "IPC under Broker.cv"
        f = dict(
            op=op,
            scope=self.m.scope,
            run=self.m.run,
            manifest=self.book.auth.binding,
            seq=self.book.seq,
            **fields,
        )
        self.events.append(op)
        if self.fault == op:
            raise PermissionError("test_refusal")
        self.book.accept(f)
        return f

    def connection(self):
        ctx = self

        class Sink:
            def sendall(self, raw):
                ctx.sent.append(raw)
                if ctx.fault == "lost" and len(ctx.sent) == 2:
                    raise OSError("closed")

            def close(self):
                pass

        class Capture(http.client.HTTPConnection):
            def connect(self):
                # Feed only the connect *shape* directly; no socket construction or audit event emission.
                ctx.obs.audit("http.client.connect", (self, self.host, self.port))
                self.sock = Sink()
                ctx.obs.audit("socket.connect", (self.sock, (self.host, self.port)))

            def getresponse(self):
                item = ctx.obs.local.item
                assert (
                    ctx.sent[-2] == b.wire.header(item["key"], len(ctx.sent[-1]))
                    and c.sha(ctx.sent[-1]) == item["request"]
                )
                payload = c.encode(
                    dict(
                        id=item["key"],
                        model=d.QWEN,
                        usage=dict(prompt_tokens=18, completion_tokens=3),
                        choices=[
                            dict(
                                finish_reason="stop",
                                message=dict(role="assistant", content='{"rack":1}'),
                            )
                        ],
                    )
                )
                return NS(status=200, getheader=lambda k: item["key"], read=lambda n: payload)

        return Capture

    def perform(self, stages):
        global CURRENT
        CURRENT = self.obs
        original = self.archive.put

        def put(t, suffix, data):
            if suffix == self.fault:
                raise OSError("archive_failure")  # stock PublicArchive swallows this
            return original(t, suffix, data)

        try:
            with patch.object(d, "HTTPConnection", self.connection()), patch.object(
                self.archive, "put", put
            ):
                for q in self.m.ids:
                    send = self.broker.bind(q)
                    for stage in stages:
                        body = dict(
                            model=d.QWEN,
                            messages=[
                                dict(role="system", content="Quartz"),
                                dict(role="user", content="Tile"),
                            ],
                            max_tokens=c.CAP[stage],
                            chat_template_kwargs={"enable_thinking": False},
                            temperature=0,
                            seed=0,
                            response_format={
                                "type": "json_schema",
                                "json_schema": {"name": "tile", "schema": {"type": "object"}},
                            },
                        )
                        send("fast_" + stage, c.encode(body))
        finally:
            CURRENT = None
            (self.root / "requests.jsonl").write_text(self.log.getvalue())


class Tests(unittest.TestCase):
    def case(self, n=1, fault=None):
        tmp = tempfile.TemporaryDirectory(dir=b.policy09.root())
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name) / "batch"
        root.mkdir()
        return Fixture(batch(n), root, fault)

    def test_production_serializer_and_decode_420(self):
        self.assertEqual(c.sha(Path(http.client.__file__).read_bytes()), b.HTTP)
        self.assertEqual(c.sha(Path(d.__file__).read_bytes()), b.DISPATCH)
        f = self.case(60)
        f.perform(c.STAGES)
        f.exchange("end", worker_sha="f" * 64)
        self.assertEqual(
            f.events, ["ready"] + ["permit", "headers", "body", "complete"] * 420 + ["end"]
        )
        self.assertEqual(f.book.counts()["closed"], 420)
        self.assertEqual(f.book.counts()["spent_caps"], 215040)
        self.assertEqual(len(f.sent), 840)
        self.assertEqual(len(f.broker.receipts), 420)
        for i in (1, 99, 100, 420):
            self.assertIn(f"{f.broker.batch}-{i}\r\n".encode(), f.sent[2 * i - 2])
        self.assertEqual(reconcile.partial(f.root, f.book)["generated"], 1260)

    def test_archive_refusal_before_transport(self):
        f = self.case(fault="request")
        with self.assertRaises(d.Fault):
            f.perform(["plan"])
        self.assertEqual(f.sent, [])
        self.assertEqual(f.events, ["ready"])
        self.assertTrue(f.stop)
        self.assertEqual(f.broker.inflight[d.QWEN], 0)

    def test_last_response_missing_no_recovery(self):
        f = self.case(fault="json")
        f.perform(["plan"])
        self.assertEqual(f.stop, "missing_value")
        self.assertEqual(f.book.first, "missing_value")
        self.assertFalse((f.root / "public/00001.json").exists())
        self.assertEqual(f.book.counts()["known_generated"], 3)
        self.assertEqual(len(f.book.counts()["missing_values"]), 1)
        self.assertEqual(f.book.counts()["unknown"], [])
        self.assertEqual(reconcile.partial(f.root, f.book)["generated"], 3)
        self.assertEqual(c.parse(f.log.getvalue().splitlines()[-1])["event"], "finish")
        self.assertEqual(f.broker.inflight[d.QWEN], 0)

    def test_denial_exact_byte_boundary(self):
        for event, count in [("permit", 0), ("headers", 0), ("body", 1), ("lost", 2)]:
            with self.subTest(event=event):
                f = self.case(fault=event)
                with self.assertRaises(d.Fault):
                    f.perform(["plan"])
                self.assertEqual(len(f.sent), count)
                first = f.stop
                self.assertTrue(first)
                with self.assertRaises(c.Error):
                    f.obs.check()
                self.assertEqual(f.stop, first)
                self.assertIsNone(reconcile.partial(f.root, f.book)["generated"])

    def test_no_end_after_short_or_unknown(self):
        f = self.case()
        f.perform(["plan"])
        with self.assertRaises(c.Error):
            f.exchange("end", worker_sha="f" * 64)
        with self.assertRaises(c.Error):
            f.exchange("ready")

    def test_dynamic_order_and_deadline(self):
        for n in (1, 7, 12, 59, 60):
            m = batch(n)
            self.assertEqual(m.max_calls, 7 * n)
            self.assertEqual(m.max_tokens, 3584 * n)
            raw = b"\n".join(c.encode(dict(info_need_id=q, info_need="rack " + q)) for q in m.ids)
            self.assertEqual(len(b.validate_input(raw, m, c.sha(raw))), n)
            duplicate = raw + b"\n" + raw.splitlines()[0]
            with self.assertRaises(c.Error):
                b.validate_input(duplicate, m, c.sha(duplicate))
        for n in (0, 61):
            with self.assertRaises(c.Error):
                batch(n)
        with self.assertRaises(c.Error):
            b.Batch(m.run, m.origin_ns, 3601, m.ids, m.scope)

    def test_eof_and_failed_tracking_are_not_zero(self):
        dct = dict(
            events=[dict(event="tracked_remaining", count=0)],
            failures=[("native_drain", "AccessDenied", None)],
            leader_drain_ok=False,
        )
        self.assertIsNone(owner.tracking(dct)["tracked_remaining"])
        self.assertIsNone(dct["events"][0]["count"])

    def test_interrupt_unwind_preserves_first_and_both_cleanup_steps(self):
        seen = []
        failed = []

        def denied(phase):
            seen.append(phase)
            raise PermissionError("fixture")

        def close():
            seen.append("close")
            return {"rc": -9}

        def fail(phase, e):
            failed.append(phase)

        card = lambda i: NS(i=i, uid=i, guard_lock=lambda: seen.append(("lock", i)))
        r = NS(
            physical=NS(check=denied),
            old=NS(reap=lambda w: seen.append("reap") or -9),
            worker=object(),
            q=card(0),
            med=card(1),
            guard=NS(
                idle=lambda i: seen.append(("idle", i)) or i,
                checkweights=lambda: seen.append("weights"),
            ),
            obs=NS(pipe_end=NS(wait=lambda _: False)),
            pipe=NS(eof=False, first="denied"),
        )
        r.q.p = object()
        r.q.close = close
        result = owner.unwind(r, tr.Book(batch(1)), False, fail)
        self.assertEqual(
            seen,
            [
                "drain",
                "reap",
                "close",
                ("lock", 0),
                ("idle", 0),
                ("lock", 1),
                ("idle", 1),
                "weights",
            ],
        )
        self.assertEqual(failed[0], "drain_resources")
        self.assertIsNone(result["tracked_remaining"])

    def test_missing_ready_and_metadata_injection(self):
        m = batch(1)
        for rogue in [dict(op="ready", text="forbidden"), dict(op="end", worker_sha="e" * 64)]:
            book = tr.Book(m)
            with self.assertRaises(c.Error):
                book.accept(
                    dict(seq=0, run=m.run, manifest=book.auth.binding, scope=m.scope, **rogue)
                )
            self.assertFalse(book.ready)
            self.assertFalse(book.end)

    def test_asset_and_input_record_shape(self):
        m = batch(7)
        x = {k: "9" * 64 for k in b.BINDINGS}
        x.update(
            run=m.run,
            ids=m.ids,
            origin_ns=m.origin_ns,
            deadline_s=120,
            base=c.BASE,
            topology=b.policy09.TOPOLOGY,
            policy="ordinary_v3_cold",
            argv=b.EAGER,
            sources=b.policy09.REQUIRED_SOURCE,
            caps=c.CAP,
            limits=[7, 3584, 49, 25088],
            integration=b.source_pin(),
        )
        self.assertEqual(b.validate_record(c.encode(x), m.origin_ns)[0].n, 7)
        for k in b.BINDINGS:
            with self.assertRaises(c.Error):
                b.validate_record(c.encode({a: v for a, v in x.items() if a != k}), m.origin_ns)
        with self.assertRaises(c.Error):
            b.validate_record(c.encode(dict(x, deadline_s=3601)), m.origin_ns)

    def test_shared_stop_child_and_racing_body(self):
        import resources, threading, subprocess

        f = self.case()
        stop = resources.Stop()
        self.addCleanup(stop.close)
        f.obs.session = resources.Bound(f, stop)
        ready = threading.Event()
        released = threading.Event()
        calls = []
        errors = []
        original = f.connection

        def paused():
            class Paused(original()):
                def connect(self):
                    super().connect()
                    send = self.sock.sendall

                    def hold(data):
                        send(data)
                        ready.set()
                        assert released.wait(10)

                    self.sock.sendall = hold

            return Paused

        f.connection = paused

        def lane():
            try:
                f.perform(["plan"])
            except d.Fault:
                errors.append("blocked")

        t = threading.Thread(target=lane)
        t.start()
        try:
            self.assertTrue(ready.wait(5))
            code = "import sys;sys.path.insert(0,sys.argv[1]);import resources;resources.c.local_only();s=resources.Stop(tuple(map(int,sys.argv[2:])));s.trip('first_refusal');s.trip('second');assert s.local=='first_refusal';s.close()"
            subprocess.run(
                [sys.executable, "-IB", "-c", code, str(b.HERE), *map(str, stop.fd)],
                pass_fds=stop.fd,
                timeout=5,
                check=True,
            )
            for _ in (1, 2):
                with self.assertRaises(c.Error):
                    stop.check_stop()
        finally:
            released.set()
            t.join(10)
        self.assertFalse(t.is_alive())
        self.assertEqual(errors, ["blocked"])
        self.assertEqual(len(f.sent), 1)
        self.assertEqual(stop.terminal_reason(), "first_refusal")
        with self.assertRaises(c.Error):
            stop.check_stop()
        self.assertEqual(f.events, ["ready", "permit", "headers"])
        self.assertIsNone(f.book.counts()["generated"])

    def test_unissued_boundaries(self):
        for fn, args in [
            (b.consume_external_approval, (time.monotonic_ns(),)),
            (b.redeem_inherited_child, ()),
            (b.require_issued, ({"approved": True}, "worker")),
        ]:
            with self.assertRaises(c.Error):
                fn(*args)
        self.assertNotIn("torch", sys.modules)
        self.assertNotIn("sglang", sys.modules)


if __name__ == "__main__":
    unittest.main()
