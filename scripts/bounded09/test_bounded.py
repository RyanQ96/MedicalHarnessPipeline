"""CPU integration and adversarial receiver tests. Only generated .runs/<new uuid> files."""

import dataclasses
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c
import controller
import receiver


def manifest(n=6, fault="none", seconds=120):
    return c.Manifest(
        uuid.uuid4().hex, time.monotonic_ns(), seconds, c.pairs(n), c.source_pin(), fault
    )


def frame(m, i=1, stage="plan", ordinal=1, q=0):
    return dict(
        manifest=c.pin(m.spec()),
        run=m.run,
        op="permit",
        item=dict(
            batch="b",
            index=i,
            key=f"b-{i}",
            qid=m.ids[q],
            stage=stage,
            ordinal=ordinal,
            request="a" * 64,
            cap=c.CAP[stage],
            message_bytes=8,
            model=c.MODEL,
        ),
    )


class ContractTests(unittest.TestCase):
    def test_sealed_population(self):
        m = manifest()
        self.assertEqual(c.Manifest.load(c.parse(c.encode(m.spec()))), m)
        for rows in [
            (),
            m.rows[:2] + m.rows[:2],
            tuple(reversed(m.rows)),
            (m.rows[0], (m.rows[1][0], m.rows[0][1])),
        ]:
            with self.assertRaises(c.Error):
                dataclasses.replace(m, rows=rows)
        for n in (0, True, 61):
            with self.assertRaises(c.Error):
                c.pairs(n)
        for d in (0, 3601, True):
            with self.assertRaises(c.Error):
                dataclasses.replace(m, deadline_s=d)
        for k, v in [
            ("total", [99, 99999]),
            ("mamba", 21),
            ("running", 5),
            ("live", True),
            ("queue", 1),
            ("workers", 7),
        ]:
            with self.assertRaises(c.Error):
                c.Manifest.load(dict(m.spec(), **{k: v}))

    def test_admission_and_first_fault(self):
        m = manifest()
        g = c.Authority(m)
        p = frame(m)
        g.check(p, m.origin_ns)
        with self.assertRaises(c.Error):
            g.check(p, m.origin_ns + 1)
        first = g.first
        with self.assertRaises(c.Error):
            g.check(frame(m, 2, q=1), m.origin_ns + 2)
        self.assertEqual(first, g.first)
        self.assertEqual(len(g.grants), 1)
        self.assertEqual(g.reserved, 288)

    def test_exact_caps(self):
        m = manifest(2)
        g = c.Authority(m)
        for q in range(2):
            for j, s in enumerate(c.STAGES, 1):
                p = frame(m, q * 7 + j, s, j, q)
                g.check(p, m.origin_ns)
                g.check(
                    dict(
                        p, op="complete", stop=True, prompt=100, completion=c.CAP[s], value="b" * 64
                    ),
                    m.origin_ns,
                )
        self.assertEqual((len(g.grants), g.reserved), (14, 7168))
        self.assertEqual(g.reserved, m.max_tokens)
        with self.assertRaises(c.Error):
            g.check(frame(m, 15), m.origin_ns)

    def test_permit_limits(self):
        m = manifest()
        g = c.Authority(m)
        for i in range(4):
            g.check(frame(m, i + 1, q=i), m.origin_ns)
        with self.assertRaises(c.Error):
            g.check(frame(m, 5, q=4), m.origin_ns)
        for k, v in [
            ("cap", 289),
            ("ordinal", 2),
            ("model", "other"),
            ("message_bytes", 32768),
            ("stage", "g1_propose"),
            ("qid", "foreign"),
        ]:
            p = frame(m)
            p["item"][k] = v
            with self.assertRaises(c.Error):
                c.Authority(m).check(p, m.origin_ns)
        with self.assertRaises(c.Error):
            c.Authority(m).check(frame(m), m.expires)


class ProcessTests(unittest.TestCase):
    def execute(self, m):
        path, status = controller.once(m)
        self.addCleanup(shutil.rmtree, path)
        report = receiver.load(path / "result.json")
        self.assertEqual(len(report["slots"]), m.n)
        self.assertFalse(report["within_60s"])
        self.assertFalse(report["service_measured"])
        self.assertEqual(receiver.digest(path / "result.json"), status["result_sha"])
        command = [sys.executable, "-IB", str(c.HERE / "receiver.py")]
        for k in ["run", "manifest_sha", "parent_sha", "result_sha"]:
            command.extend(["--" + k, status[k]])
        answer = subprocess.run(command, capture_output=True, timeout=30, check=False)
        self.assertIn(answer.returncode, (0, 2), answer.stderr[-700:])
        self.assertTrue(json.loads(answer.stdout)["consistent"])
        self.assertEqual(answer.returncode == 0, status["cpu_complete"])
        return path, status, report

    def test_real_runner_6_12_60(self):
        for n in (6, 12, 60):
            with self.subTest(n=n):
                out, x, r = self.execute(manifest(n))
                self.assertTrue(x["cpu_complete"], x)
                self.assertEqual(r["valid"], n)
                self.assertTrue(r["inventory_complete"])
                self.assertEqual(r["calls"], n * 6 + n // 2)
                self.assertLessEqual(r["broker_peak"], 4)
                self.assertEqual(r["worker_peak"], 6)
                self.assertTrue(
                    all(
                        row["attempts"] == 6 + int(row["slot"] % 2 == 0)
                        and row["known_usage"]
                        and row["state_known"]
                        and row["trace"]
                        for row in r["slots"]
                    )
                )
                self.assertLess(r["slots"][min(n - 1, 6)]["start_s"], r["slots"][0]["end_s"])
                self.assertTrue(any(q["end_s"] < r["slots"][0]["end_s"] for q in r["slots"][1:]))
                self.assertEqual(
                    [q["delivered_s"] for q in r["slots"]],
                    sorted(q["delivered_s"] for q in r["slots"]),
                )
                print(
                    "cpu-only",
                    n,
                    {
                        k: r[k]
                        for k in (
                            "calls",
                            "generated",
                            "broker_peak",
                            "worker_peak",
                            "archive_bytes",
                            "largest_file",
                            "wall_s",
                        )
                    },
                )

    def test_empty_not_missing(self):
        out, x, r = self.execute(manifest(fault="empty"))
        self.assertFalse(x["cpu_complete"])
        self.assertTrue(r["inventory_complete"], x)
        self.assertEqual(x["valid"], 5)
        self.assertEqual(r["slots"][0]["status"], "failed")
        self.assertTrue(r["slots"][0]["trace"])
        self.assertEqual(r["slots"][0]["attempts"], 7)
        self.assertTrue(r["slots"][0]["known_usage"])

    def test_denial_or_partial(self):
        for fault, why in [
            ("deny", "guard_denied"),
            ("loss", "transport_lost"),
            ("duplicate", "duplicate_or_capacity"),
            ("skipped", "stage_order"),
            ("usage", "usage_or_stop"),
            ("crash", "child_exit"),
        ]:
            with self.subTest(fault=fault):
                out, x, r = self.execute(manifest(fault=fault))
                self.assertFalse(r["cpu_complete"])
                self.assertFalse(r["inventory_complete"])
                self.assertEqual(x["first"], why, x)
                events = receiver.lines(out / "permits.jsonl")
                self.assertTrue(events)
                if fault != "crash":
                    self.assertFalse(events[-1]["accepted"])
                    self.assertTrue(all(e["accepted"] for e in events[:-1]))
                if fault in ("loss", "usage", "crash"):
                    self.assertGreater(sum(z.get("unknown_grants", 0) for z in r["slots"]), 0)
                    self.assertTrue(any(z["usage_unknown"] for z in r["tickets"]))
                if fault == "deny":
                    self.assertEqual(sum(z["grants"] for z in r["slots"]), 1)
                    self.assertTrue(any(z["refused"] and not z["grant"] for z in r["tickets"]))

    def test_tamper_and_once(self):
        m = manifest()
        out, x, r = self.execute(m)
        self.assertTrue(x["cpu_complete"])
        with self.assertRaises(FileExistsError):
            controller.once(m)
        with self.assertRaises(c.Error):
            receiver.inspect(out, "0" * 64, x["parent_sha"])
        for name in (
            "batch/public/00001.request",
            "batch/public/00001.json",
            "batch/public/index.json",
            "batch/traces/tile_000.json",
            "batch/requests.jsonl",
            "batch/answers.jsonl",
            "batch/metrics.json",
            "permits.jsonl",
        ):
            path = out / name
            saved = path.read_bytes()
            path.unlink()
            try:
                got = receiver.inspect(out, x["manifest_sha"], x["parent_sha"])
                self.assertFalse(got["cpu_complete"], name)
                self.assertEqual(len(got["slots"]), m.n)
            finally:
                path.write_bytes(saved)

    def test_expired_without_child(self):
        m = dataclasses.replace(manifest(seconds=1), origin_ns=time.monotonic_ns() - 2 * c.NS)
        out, x, r = self.execute(m)
        self.assertEqual(x["first"], "expired_or_changed")
        self.assertFalse((out / "batch").exists())
        self.assertTrue(all(row["status"] == "unobserved" for row in r["slots"]))


if __name__ == "__main__":
    c.local_only()
    unittest.main()
