"""Offline-only acceptance. Each injected ordering is built with events, never sleeps."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare
import inventory as inv
from broker import Broker, Receipt, Limits, Halt, Q, G, MODELS, Fair, raw, sha
from replay import replay
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Barrier
import time
import unittest


def echo(t, body, until):
    return Receipt(t.uid, t.model, t.request, b"{}")


def issue(b, s, node, model=Q):
    return b.call(s, node, model, raw({"model": model}))


class FullPath(unittest.TestCase):
    def test_inline_equals_two_queues_with_forced_overlap_and_refill(self):
        d, events = compare.paired(6)
        stats = d["parallel"]
        self.assertTrue(d["matched"])
        self.assertTrue(d["ordered_join"])
        self.assertEqual(stats["completed"], {Q: 132, G: 78})
        self.assertEqual(stats["ready_peak"], {Q: 1, G: 1})
        self.assertFalse(d["service_measured"])
        self.assertIsNone(d["sla"])
        # Not just two existing calls. Prove the particular independent edges overlap in the ledger.
        nodes = {e["ticket"]: (e["slot"], e["node"]) for e in events if e["kind"] == "park"}
        at = {(nodes[e["ticket"]], e["kind"]): e["seq"] for e in events if e["ticket"] in nodes}
        for a, b in [((0, "plan"), (1, "claim_check")), ((0, "read.0"), (0, "check.1"))]:
            self.assertLess(
                max(at[a, "dispatch"], at[b, "dispatch"]), min(at[a, "finish"], at[b, "finish"])
            )
        for i in range(3):
            self.assertLess(at[(0, f"check.{i}"), "finish"], at[(0, "report_merge"), "park"])

    def test_full_writer_verdict_and_fallback(self):
        for fault in ("reject_one", "unsafe"):
            with self.subTest(fault=fault):
                b, r = inv.run(2, fault=fault)
                s = replay(b.log, b.graphs, b.l, r)
                self.assertTrue(s["clean"])
                self.assertFalse(r[1]["fallback"])
                self.assertEqual(
                    r[0]["stages"][-5:],
                    [
                        "full_writer_write",
                        "full_writer_complete",
                        "full_writer_local",
                        "full_writer_whole",
                        "full_writer",
                    ],
                )
                if fault == "reject_one":
                    self.assertEqual(r[0]["kept"], [2, 3])
                    self.assertEqual(r[0]["refs"], 2)
                else:
                    self.assertTrue(r[0]["fallback"])
                    self.assertEqual(r[0]["kept"], [])
                    self.assertEqual(r[0]["reason"], "empty_after_admission")

    def test_last_unknown_cannot_become_scientific_fallback(self):
        b, r = inv.run(1, fault="unknown")
        d = replay(b.log, b.graphs, b.l, r)
        self.assertFalse(d["clean"])
        self.assertEqual(d["first"], "transport_unknown")
        self.assertEqual(d["terminal"], {"finish": 30, "unknown": 1})
        self.assertEqual(d["slots_unexported"], [0])
        self.assertEqual(r, [None])
        self.assertEqual(len(b.unknown), 1)

    def test_no_materialized_future_per_manifest(self):
        b, r = inv.run(12, Limits(questions=3, reports=2, qwen=1, gpt=1, ready=1))
        d = replay(b.log, b.graphs, b.l, r)
        self.assertEqual([x["slot"] for x in r], list(range(12)))
        self.assertEqual(d["requests"], 420)
        self.assertLessEqual(d["window"], 3)
        self.assertEqual(d["active_peak"], {Q: 1, G: 1})
        self.assertEqual(len(b.threads), 2)
        self.assertFalse(any(t.is_alive() for t in b.threads))

    def test_replay_rejects_tampered_join_digest_identity_and_order(self):
        b, r = inv.run(2)
        replay(b.log, b.graphs, b.l, r)
        for k, v in [
            ("needs", []),
            ("model", G),
            ("request", "bad"),
            ("ticket", "wrong"),
            ("slot", 1),
        ]:
            journal = deepcopy(b.log)
            e = next(e for e in journal if e.get("slot") == 0 and e.get("node") == "report_merge")
            e[k] = v
            with self.assertRaises(Halt):
                replay(journal, b.graphs, b.l, r)
        with self.assertRaises(Halt):
            replay(b.log, b.graphs, b.l, r[::-1])
        with self.assertRaises(Halt):
            replay(b.log[:-1], b.graphs, b.l, r)
        journal = deepcopy(b.log)
        e = next(e for e in journal if e["kind"] == "finish")
        e["kind"] = "late"
        with self.assertRaises(Halt):
            replay(journal, b.graphs, b.l, r)


class Bounds(unittest.TestCase):
    def test_invalid_settings_and_unknown_nodes(self):
        for opts in (
            dict(gpt=0),
            dict(questions=True),
            dict(ready=33),
            dict(attempts=201),
            dict(timeout=0),
        ):
            with self.assertRaises(Halt):
                Limits(**opts)
        for n in [0, True, 117]:
            with self.assertRaises(Halt):
                inv.inventory(n)
        for m in [[], [{"a": (Q, ("a",))}], [{"a": ("other", ())}]]:
            with self.assertRaises(Halt):
                Broker(m, {Q: echo, G: echo}, Limits())
        with self.assertRaises(Halt):
            Broker([inv.graph(3)], {Q: echo, G: echo}, Limits(attempts=30))

    def test_fail_closed_and_once(self):
        for scenario in ["early", "replay", "wrong_model", "export", "oversized", "unbound"]:
            with self.subTest(scenario=scenario):
                b = Broker([{"a": (Q, ()), "b": (G, ("a",))}], {Q: echo, G: echo}, Limits())
                with self.assertRaises(Halt):
                    with b:
                        if scenario != "unbound":
                            b.register(0)
                        if scenario == "early":
                            issue(b, 0, "b", G)
                        if scenario == "wrong_model":
                            issue(b, 0, "a", G)
                        if scenario == "export":
                            b.export(0, "0" * 64)
                        if scenario == "oversized":
                            b.call(0, "a", Q, b"x" * (b.l.request_bytes + 1))
                        issue(b, 0, "a")
                        issue(b, 0, "a")
                self.assertTrue(b.first)
                self.assertLessEqual(len(b.seen), 1)
                with self.assertRaises(Halt):
                    b.__enter__()

    def test_round_robin_and_fifo(self):
        ring = Fair(4)
        for i, k in [(0, "0a"), (0, "0b"), (0, "0c"), (3, "3a"), (1, "1a"), (1, "1b")]:
            ring.add(i, k)
        self.assertEqual([ring.take() for _ in range(6)], ["0a", "1a", "3a", "0b", "1b", "0c"])

    def test_backpressure_and_no_head_of_line_across_models(self):
        entered = Event()
        release = Event()
        g_called = Event()

        def q(t, body, until):
            if t.node == "a":
                entered.set()
                assert release.wait(5)
            return echo(t, body, until)

        def g(t, body, until):
            g_called.set()
            return echo(t, body, until)

        graph = {k: (Q, ()) for k in ["a", "b", "c"]}
        graph["g"] = (G, ())
        b = Broker([graph], {Q: q, G: g}, Limits(1, 4, 1, 1, 1))
        with b, ThreadPoolExecutor(4) as ex:
            b.register(0)
            f = ex.submit(issue, b, 0, "a")
            self.assertTrue(entered.wait(5))
            try:
                others = [ex.submit(issue, b, 0, node) for node in ("b", "c")]
                with b.cv:
                    self.assertTrue(b.cv.wait_for(lambda: b.parked[Q].size == 1, 5))
                other = ex.submit(issue, b, 0, "g", G)
                self.assertTrue(g_called.wait(5))
                self.assertEqual(other.result(5), b"{}")
                self.assertFalse(any(t.done() for t in others))
            finally:
                release.set()
            for t in [f, *others]:
                t.result(5)
            b.export(0, sha(b"row"))
        d = replay(b.log, b.graphs, b.l)
        self.assertTrue(d["clean"])
        self.assertEqual(d["ready_peak"][Q], 1)

    def test_global_unknown_cancels_waiters_and_late_is_not_delivered(self):
        rendezvous = Barrier(2)
        allow = Event()
        late = Event()

        def q(t, body, until):
            rendezvous.wait(5)
            assert allow.wait(5)
            raise OSError("unknown")

        def g(t, body, until):
            rendezvous.wait(5)
            assert late.wait(5)
            return echo(t, body, until)

        b = Broker(
            [{"a": (Q, ()), "b": (G, ()), "c": (Q, ()), "d": (Q, ())}],
            {Q: q, G: g},
            Limits(1, 4, 1, 1, 1),
        )
        with self.assertRaises(Halt):
            with b, ThreadPoolExecutor(4) as ex:
                b.register(0)
                fs = [
                    ex.submit(issue, b, 0, k, m)
                    for k, m in [("a", Q), ("b", G), ("c", Q), ("d", Q)]
                ]
                try:
                    with b.cv:
                        self.assertTrue(
                            b.cv.wait_for(
                                lambda: b.parked[Q].size == 1 and b.active[Q] == b.active[G] == 1, 5
                            )
                        )
                    allow.set()
                    with b.cv:
                        self.assertTrue(b.cv.wait_for(lambda: b.first is not None, 5))
                    with self.assertRaises(Halt):
                        issue(b, 0, "new", G)
                finally:
                    allow.set()
                    late.set()
                for f in fs:
                    with self.assertRaises(Halt):
                        f.result(5)
        d = replay(b.log, b.graphs, b.l)
        self.assertEqual(d["terminal"], {"late": 1, "unknown": 1, "cancel": 2})
        self.assertEqual(d["first"], "transport_unknown")

    def test_foreign_receipt_or_oversize_stop(self):
        for uid, body, why in [
            ("bad", b"{}", "receipt_binding"),
            (None, b"too long", "receipt_shape"),
        ]:

            def wrong(t, req, until):
                return Receipt(uid or t.uid, t.model, t.request, body)

            b = Broker([{"a": (Q, ())}], {Q: wrong, G: echo}, Limits(response_bytes=4))
            with self.assertRaises(Halt):
                with b:
                    b.register(0)
                    issue(b, 0, "a")
            self.assertEqual(b.first, why)
            self.assertEqual(len(b.unknown), 1)

    def test_deadline_and_cross_batch_reuse_leave_terminal_journal_closed(self):
        b = Broker([{"a": (Q, ())}], {Q: echo, G: echo}, Limits())
        with b:
            b.register(0)
            issue(b, 0, "a")
            b.export(0, sha(b"row"))
        sealed = raw(b.log)
        with self.assertRaises(Halt):
            issue(b, 0, "a")
        self.assertEqual(sealed, raw(b.log))
        self.assertTrue(replay(b.log, b.graphs, b.l)["clean"])

    def test_expired_no_admission(self):
        b = Broker(
            [{"a": (Q, ())}],
            {Q: echo, G: echo},
            Limits(timeout=1),
            time.monotonic_ns() - 2_000_000_000,
        )
        with self.assertRaises(Halt):
            with b:
                b.register(0)
        self.assertEqual(b.first, "deadline")
        self.assertFalse(b.seen)


if __name__ == "__main__":
    unittest.main()
