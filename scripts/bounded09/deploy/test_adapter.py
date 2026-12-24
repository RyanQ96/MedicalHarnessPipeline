"""Pure Python + isolated synthetic V3 CPU processes, never invokes a service."""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adapter as a
from adapter import p, c, wire, safety


def sample(n=60):
    return c.Manifest(uuid.uuid4().hex, time.monotonic_ns(), 120, c.pairs(n), p.BASE_PIN)


def permit(m, i=99, q=0, batch="a" * 32, ordinal=1):
    stage = c.STAGES[ordinal - 1]
    item = dict(
        index=i,
        qid=m.ids[q],
        batch=batch,
        key=f"{batch}-{i}",
        ordinal=ordinal,
        stage=stage,
        model=c.MODEL,
        cap=c.CAP[stage],
        message_bytes=12,
        request=c.sha(b"quartz"),
    )
    return dict(item=item, run=m.run, manifest=c.pin(m.spec()), op="permit", scope="toy")


def cycle(w, f, *, mutate=None):
    k = f["item"]["key"]
    conn = object()
    w.event("permit", k, frame=f)
    w.event("connect", k, conn=conn, address=("127.0.0.1", 32571))
    raw = wire.header(k, 6)
    w.event("headers", k, conn=conn, raw=mutate(raw) if mutate else raw)
    w.event("body", k, conn=conn, raw=b"quartz")
    w.event(
        "complete",
        k,
        conn=conn,
        frame=dict(
            f, op="complete", stop=True, prompt=1, completion=f["item"]["cap"], value="b" * 64
        ),
    )


class WireTests(unittest.TestCase):
    def test_every_index_through_420(self):
        m = sample()
        w = wire.Wire(m, "toy")
        for i in range(1, 421):
            cycle(w, permit(m, i, (i - 1) // 7, ordinal=1 + (i - 1) % 7))
        self.assertEqual(w.auth.reserved, 215040)
        self.assertEqual(len(w.auth.finished), 420)
        for i in [99, 100, 420]:
            self.assertEqual(w.state["a" * 32 + "-" + str(i)][0], "spent")
        with self.assertRaises(c.Error):
            cycle(wire.Wire(m, "toy"), permit(m, 421))

    def test_duplicate_confusable_and_wrong_batch(self):
        m = sample()
        f = permit(m, 100)
        k = f["item"]["key"].encode()
        for fn in [
            lambda b: b[:-2] + b"x-request-id: " + k + b"\r\n\r\n",
            lambda b: b[:-2] + b"X-Request-ID: " + k + b"\r\n\r\n",
            lambda b: b.replace(k, k + b"0"),
            lambda b: b.replace(k, b"b" * 32 + b"-100"),
            lambda b: b.replace(k, k[:-3] + b"0100"),
            lambda b: b.replace(b"Content-Length", b" Transfer-Encoding"),
            lambda b: b + b"1",
            lambda b: b.replace(b"POST", b"GET"),
        ]:
            w = wire.Wire(m, "toy")
            with self.assertRaises(c.Error):
                cycle(w, f, mutate=fn)
            first = w.first
            with self.assertRaises(c.Error):
                cycle(w, permit(m, 101, 1))
            self.assertEqual(first, w.first)
            self.assertEqual(len(w.auth.grants), 1)
        for bad in [permit(m, 100, 1), permit(m, 101, 1, batch="d" * 32)]:
            w = wire.Wire(m, "toy")
            cycle(w, f)
            with self.assertRaises(c.Error):
                cycle(w, bad)

    def test_unpermitted_replay_or_wrong_connection(self):
        m = sample()
        f = permit(m)
        k = f["item"]["key"]
        conn = object()
        w = wire.Wire(m, "toy")
        with self.assertRaises(c.Error):
            w.event("connect", k, conn=conn, address=("127.0.0.1", 32571))
        for op in ("swap", "body", "repeat", "expire"):
            w = wire.Wire(m, "toy")
            w.event("permit", k, frame=f)
            w.event("connect", k, conn=conn, address=("127.0.0.1", 32571))
            w.event("headers", k, conn=conn, raw=wire.header(k, 6))
            if op == "repeat":
                w.event("body", k, conn=conn, raw=b"quartz")
            with self.assertRaises(c.Error):
                w.event(
                    "body",
                    k,
                    conn=object() if op == "swap" else conn,
                    raw=b"QUARTZ" if op == "body" else b"quartz",
                    now=m.expires if op == "expire" else None,
                )


class PolicyTests(unittest.TestCase):
    def test_live_is_always_refused(self):
        for bogus in [None, 60, {"cpu_complete": True}, {k: True for k in p.BLOCKED}]:
            with self.assertRaisesRegex(c.Error, "live_disabled"):
                p.deployment(bogus)
        self.assertEqual(c.source_pin(), p.BASE_PIN)
        for n, d in [(0, 120), (61, 120), (True, 120), (1, 3601), (1, 0)]:
            with self.assertRaises(c.Error):
                p.issue(n, d)

    def test_intake_not_self_authenticating(self):
        for key in [
            "rows",
            "assets",
            "required_sources",
            "topology",
            "config",
            "base",
            "adapter",
            "live",
            "total",
            "resources",
            "required_live_interfaces",
        ]:
            run = uuid.uuid4().hex
            obj = p.spec(run, 7, 120, "none")
            path = p.location(run).with_suffix(".toy")
            self.addCleanup(path.unlink)
            if key == "resources":
                obj[key]["disk_available"] = 0
            else:
                obj[key] = True
            changed = c.seal(path, obj)
            with self.assertRaises(c.Error):
                p.intake(run, changed)

    def test_budgets_including_receiver_and_reserve(self):
        for n in [1, 7, 12, 59, 60]:
            r = p.resources(n)
            p.fit(r, n)
            for key, needed in [
                ("disk", r["payload"] + r["fs_overhead"] + r["disk_reserve"]),
                ("ram", sum(r["ram"].values()) + r["ram_reserve"]),
            ]:
                s = copy.deepcopy(r)
                s[key + "_available"] = needed
                p.fit(s, n)
                s[key + "_available"] -= 1
                with self.assertRaises(c.Error):
                    p.fit(s, n)
        m = sample()
        meter = p.Meter(m)
        for f, kind in meter.rules.items():
            meter.charge(f, meter.limits["limits"][kind][1])
        with self.assertRaises(c.Error):
            meter.charge("accept.json", 1)
        with self.assertRaises(c.Error):
            meter.charge("manifest.json", 0)

    def test_streaming_scope_and_oversize(self):
        m = sample()
        out = p.location(m.run)
        out.mkdir()
        self.addCleanup(shutil.rmtree, out)
        file = out / "manifest.json"
        file.write_bytes(b"x" * (p.CHUNK + 1))
        self.assertEqual(p.inventory(out, m)["payload"], p.CHUNK + 1)
        with file.open("wb") as f:
            f.truncate(4 * p.M + 1)
        with self.assertRaises(c.Error):
            p.inventory(out, m)
        file.unlink()
        file.symlink_to(out / "absent")
        with self.assertRaises(c.Error):
            p.inventory(out, m)
        file.unlink()
        (out / "unexpected").touch()
        with self.assertRaises(c.Error):
            p.inventory(out, m)

    def test_release_never_rewrites_first_idle_or_unknown_children(self):
        parent = {"intent": "fixture", "rc": 0}
        life = safety.lifecycle(parent, "idle")
        self.assertEqual(safety.assess(life, parent), ["idle"])
        life["steps"][0]["data"]["observed_children"] = None
        self.assertEqual(safety.assess(life, parent), ["drain", "idle"])
        life["steps"][3]["data"]["observer"] = life["owner"]
        with self.assertRaises(c.Error):
            safety.assess(life, parent)
        for i in range(4):
            life = safety.lifecycle(parent, "none")
            life["steps"].pop(i)
            with self.assertRaises(c.Error):
                safety.assess(life, parent)


class Integration(unittest.TestCase):
    def run_case(self, n, fault="none"):
        run, intent = p.issue(n, fault=fault)
        out = p.location(run)
        self.addCleanup(out.with_suffix(".toy").unlink)
        self.addCleanup(shutil.rmtree, out, True)
        z = a.execute(run, intent, time.monotonic_ns())
        args = [
            sys.executable,
            "-IB",
            str(p.HERE / "adapter.py"),
            "verify",
            "--run",
            run,
            "--intent",
            intent,
            "--receipt",
            z["receipt"],
        ]
        check = subprocess.run(args, capture_output=True, timeout=45)
        v = json.loads(check.stdout)
        self.assertTrue(v.get("consistent"), v)
        self.assertEqual(v["fixture_complete"], fault == "none", v)
        self.assertEqual(check.returncode, 0 if fault == "none" else 2)
        self.assertFalse(v["live"] or v["service_measured"] or v["within_60s"])
        return z, v, out

    def test_dynamic_manifests(self):
        for n in (1, 7, 12, 16, 59, 60):
            with self.subTest(n=n):
                z, v, out = self.run_case(n)
                calls = 6 * n + (n + 1) // 2
                self.assertTrue(all(v["counts"][k] == calls for k in ["grants", "posts", "closed"]))
                self.assertEqual(v["valid"], n)
                self.assertEqual(v["counts"]["reserved"], 2944 * n + 640 * ((n + 1) // 2))
                print(n, calls, v["inventory"]["payload"], v["inventory"]["by_kind"])

    def test_negative_e2e(self):
        for fault, why in [
            ("empty", "invalid_export"),
            ("guard", "guard_denied"),
            ("usage", "usage_or_stop"),
            ("loss", "transport_lost"),
            ("crash", "child_exit"),
            ("trace", "archive_write"),
            ("wire", "duplicate_or_invalid_header"),
            ("late", "deadline"),
            ("idle", "idle"),
            ("drain", "drain"),
            ("release", "release"),
            ("log", "log_quota"),
        ]:
            with self.subTest(fault=fault):
                z, v, out = self.run_case(7, fault)
                self.assertEqual(v["first"], why, v)
                d = v["counts"]
                if fault in ("usage", "loss", "crash", "guard", "wire"):
                    self.assertGreater(d["unknown"], 0)
                    self.assertIsNone(d["generated"])
                if fault in ("guard", "wire"):
                    self.assertEqual((d["grants"], d["posts"]), (1, 0))
                if fault == "late":
                    self.assertFalse((out / "batch").exists())
                if fault == "empty":
                    self.assertEqual(v["valid"], 6)
                if fault in ("idle", "release", "drain"):
                    self.assertEqual(v["valid"], 7)

    def test_external_receipt_and_reuse(self):
        z, v, out = self.run_case(1)
        run, intent = z["run"], z["intent"]
        with self.assertRaises(FileExistsError):
            a.execute(run, intent, time.monotonic_ns())
        for args in [(run, intent, "0" * 64), (run, "0" * 64, z["receipt"])]:
            with self.assertRaises(c.Error):
                a.verify(*args)
        for name in (
            "posts.jsonl",
            "lifecycle.json",
            "batch/public/00001.request",
            "result.json",
            "accept.json",
        ):
            file = out / name
            saved = file.read_bytes()
            file.write_bytes(saved + b" ")
            try:
                with self.assertRaises(c.Error):
                    a.verify(run, intent, z["receipt"])
            finally:
                file.write_bytes(saved)


if __name__ == "__main__":
    c.local_only()
    unittest.main()
