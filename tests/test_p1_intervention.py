"""Test transport and evidence boundaries with scripted answers, never semantic accuracy."""

from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from medharness import comparison_completion as comparison
from scripts import preserve_runner as runner
from tests.test_preserve_runner import Service
from tests.test_p1_reuse import make, snapshot
from tests.test_preserve_arms import Backend, run
from tests.test_report_contract import sample


class Intervention(unittest.TestCase):
    def test_precommitted_examples_retain_local_sources(self):
        base = Path(__file__).resolve().parents[1]
        lock = base / "docs/results/preserve_writer/p1_witnesses.sha256"
        self.assertEqual(
            sha256(lock.read_bytes()).hexdigest(),
            "c814a9cf4843b99ead67c7ffe536ac4880587c589eab6f179332bae3180daffa",
        )
        for row in lock.read_text().splitlines():
            sig, name = row.split()
            self.assertEqual(sha256((base / name).read_bytes()).hexdigest(), sig)
        cases = runner.load(base / "tests/p1_witnesses.json")
        self.assertEqual(len({c["id"] for c in cases}), 12)
        for c in cases:
            with self.subTest(case=c["id"]):
                sources = {"S1": dict(text=c["source"], year=c.get("year"))}
                rows = [dict(text=c["draft"], source_ids=["S1"])]
                if "elsewhere" in c:
                    sources["S2"] = dict(text=c["elsewhere"])
                    rows.append(dict(text=c["elsewhere"], source_ids=["S2"]))
                args = ("What does the evidence establish?", sources, rows)
                control = comparison.request(*args, preserve=True)
                new = comparison.request(*args, explicit=True)
                self.assertNotEqual(control[0], new[0])
                self.assertEqual(control[1:], new[1:])
                self.assertEqual(new[1]["positions"][0]["excerpts"], [sources["S1"]])
                if "elsewhere" in c:
                    self.assertNotIn(c["elsewhere"], str(new[1]["positions"][0]))
                # Neither an expected nor an unacceptable string can change an address.
                for choice in ("accept", "reject"):
                    reply = {r["position"]: r["draft"] for r in new[1]["positions"]}
                    reply["sentence1"] = c[choice]
                    result = comparison.apply(rows, reply)
                    self.assertEqual([r["source_ids"] for r in result], [r["source_ids"] for r in rows])
                    self.assertEqual(result[0]["text"], c[choice])
                    with self.assertRaises(ValueError):
                        comparison.apply(rows, dict(reply, source_ids=["S2"]))
                self.assertNotEqual(c["accept"], c["reject"])

    def test_only_the_system_changes_even_against_prior_p(self):
        old, new = Backend(), Backend()
        with patch.dict(runner.writer._REVISIONS, P="preserve_comparisons"):
            _, a = run(sample(), old)
        _, b = run(sample(), new)
        self.assertEqual(set(old.physical), set(new.physical))
        for k, (wire, _) in old.physical.items():
            updated = new.physical[k][0]
            if k == "1.P.complete":
                runner.writer._paired(wire, updated)
                self.assertEqual(json.loads(updated)["messages"][0]["content"], comparison.PRESERVE_EXPLICIT)
            else:
                self.assertEqual(wire, updated)
        for k in ("B0", "B2"):
            self.assertEqual(a["candidates"][k], b["candidates"][k])

    def test_no_second_draft_on_existing_upstream(self):
        original = next(iter(runner.REUSE_ONLY))
        with self.assertRaises(ValueError):
            runner.reuse_options(SimpleNamespace(original=original, previous=None, previous_lock=None))

    def test_supplement_accounting_and_one_item_replay(self):
        with TemporaryDirectory() as directory, redirect_stdout(StringIO()):
            base = Path(directory)
            with patch.dict(runner.writer._REVISIONS, P="preserve_comparisons"):
                args = make(base, n=4, failed=(3,))
            old = snapshot(args["root"])
            up = runner.Upstream(base / "source", args["original"], args["up_plan"])
            out = base / "new"
            plan = dict(
                version=runner.VERSION,
                mode="dev",
                original=args["original"],
                up_plan=args["up_plan"],
                previous=dict(directory=str(args["root"]), digest=args["digest"]),
                panel=args["panel"],
                budget=dict(attempts=12, completion=32768),
            )
            runner.seal(out / "plan.json", plan)
            service = Service()
            with patch.object(runner, "guarded", side_effect=service):
                runner.execute(up, out, plan, live=True)
            expected = {f"{i}.P.{tag}" for i in (1, 2, 4) for tag in ("complete", "local", "whole")}
            self.assertEqual(set(service.data.physical), expected)
            new = runner.load(out / "results.lock")
            self.assertEqual(new["physical"]["attempts"], 9)
            self.assertEqual(new["physical"]["reserved"], 24576)
            self.assertEqual(new["logical_with_reuse"]["attempts"], 27)
            self.assertEqual(new["version"], "P1")
            self.assertEqual({k for d in new["records"].values() for k in d["fresh"]}, expected)
            for arm in ("O", "B0", "B2"):
                self.assertEqual((out / arm / "answers.jsonl").read_bytes(), old[Path(arm) / "answers.jsonl"])
            runner.execute(up, out, plan)
            runner.execute(up, out, plan, only=2)
            self.assertEqual(snapshot(args["root"]), old)
            with self.assertRaises(ValueError):
                runner.execute(up, out, plan, live=True)
            (out / "items/2/calls/2.shared.write.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                runner.execute(up, out, plan, only=2)
