"""Synthetic archive checks with a scripted backend. No live services or old runs."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import preserve_runner as runner
from scripts.p1_reuse import CODE, Previous
from tests.test_preserve_runner import Service, prepare


def make(root, *, errors=None, n=1, failed=(), code=CODE):
    up, out, plan = prepare(root, n=n, failed=failed)
    plan.update(code=code, original=up.lock, up_plan=runner.source.digest(root / "source/plan.json"))
    (out / "plan.json").unlink()
    runner.seal(out / "plan.json", plan)
    with patch.object(runner, "guarded", side_effect=Service(errors)), redirect_stdout(StringIO()):
        runner.execute(up, out, plan, live=True)
    return dict(root=out, digest=runner.source.digest(out / "complete.lock"), original=plan["original"],
                up_plan=plan["up_plan"], panel=plan["panel"])


def snapshot(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


class ControlReuse(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.dest = self.path / "next/items/1"

    def test_read_only_reuse_and_compare(self):
        args = make(self.path, n=3, failed=(3,))
        root = args["root"]
        before = snapshot(root)
        previous = Previous(**args)
        for i in (1, 2, 3):
            folder = self.dest.parent / str(i)
            old = root / "items" / str(i)
            previous.stage_item(i, folder, check=False)
            copied = snapshot(folder / "calls")
            self.assertEqual(len(copied), 18 if i != 3 else 0)
            self.assertEqual(copied, {p: b for p, b in snapshot(old / "calls").items()
                                     if ".P." not in p.name})
            if copied:
                for name in copied:
                    self.assertFalse((old / "calls" / name).samefile(folder / "calls" / name))
                (folder / "calls" / f"{i}.P.complete.json").write_bytes(b"unrelated replacement")
            previous.stage_item(i, folder, check=True)
            current = runner.load(old / "output.json")
            current["candidates"]["P"] = {"different": True}
            previous.compare(i, current)
        self.assertEqual(snapshot(root), before)

    def test_previous_p_receipts_and_exports_are_never_opened(self):
        args = make(self.path)
        root = args["root"]
        reads = Path.open

        def deny(path, *a, **k):
            if ".P." in path.name or path.parent == root / "P":
                raise AssertionError("Old intervention accessed")
            return reads(path, *a, **k)

        with patch.object(Path, "open", deny):
            previous = Previous(**args)
            previous.stage_item(1, self.dest, False)
            previous.stage_item(1, self.dest, True)

    def test_failed_generation_keeps_one_shared_attempt(self):
        args = make(self.path, errors={("shared", "write"): dict(finish="length", value=None)})
        previous = Previous(**args)
        previous.stage_item(1, self.dest, False)
        self.assertEqual({x.name for x in (self.dest / "calls").iterdir()},
                         {"1.shared.write." + ext for ext in ("start", "json", "request")})
        previous.stage_item(1, self.dest, True)

    def test_different_plan_panel_or_origin_rejected(self):
        args = make(self.path)
        for key in ("original", "digest", "up_plan"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                Previous(**{**args, key: "0" * 64})
        for key in ("index", "write", "state", "export", "qid"):
            panel = deepcopy(args["panel"])
            panel[0][key] = "changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                Previous(**{**args, "panel": panel})

    def test_wrong_code_rejected_even_with_its_own_valid_locks(self):
        args = make(self.path, code="0" * 64)
        with self.assertRaises(ValueError):
            Previous(**args)

    def test_fail_closed_on_each_archive_layer(self):
        args = make(self.path)
        root = args["root"]
        files = ["complete.lock", "start.lock", "plan.json", "results.lock", "closed.json",
                 "items/1/item.lock", "items/1/output.json", "items/1/generation.lock"]
        files += [arm + "/answers.jsonl" for arm in ("O", "B0", "B2")]
        files += ["items/1/calls/1." + op + "." + ext
                  for op in ("shared.write", "B2.complete", "B0.local", "B2.whole")
                  for ext in ("request", "start", "json")]
        for name in files:
            src = root / name
            before = src.read_bytes()
            src.write_bytes(before + b" ")
            with self.subTest(name=name), self.assertRaises(ValueError):
                Previous(**args)
            src.write_bytes(before)
        (root / "failure.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            Previous(**args)

    def test_forbid_overwrite_same_archive_links_and_changed_bytes(self):
        args = make(self.path)
        previous = Previous(**args)
        old = args["root"] / "items/1"
        with self.assertRaises(ValueError):
            previous.stage_item(1, old, False)
        self.dest.mkdir(parents=True)
        calls = self.dest / "calls"
        calls.symlink_to(old / "calls")
        with self.assertRaises(ValueError):
            previous.stage_item(1, self.dest, True)
        calls.unlink()
        previous.stage_item(1, self.dest, False)
        with self.assertRaises(ValueError):
            previous.stage_item(1, self.dest, False)
        (calls / "1.shared.write.json").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            previous.stage_item(1, self.dest, True)
        (old / "calls/1.shared.write.request").write_bytes(b"{}")
        with self.assertRaises(ValueError):
            previous.stage_item(1, self.dest.parent / "another", False)
        self.assertFalse((self.dest.parent / "another").exists())

    def test_compare_checks_bindings_control_events_and_ordered_cli_bytes(self):
        args = make(self.path)
        previous = Previous(**args)
        old = runner.load(args["root"] / "items/1/output.json")
        for path in (("bindings",), ("original",), ("candidates", "B0", "events"),
                     ("candidates", "B2", "outcome"), ("candidates", "B2", "bindings")):
            changed = deepcopy(old)
            obj = changed
            for key in path[:-1]:
                obj = obj[key]
            obj[path[-1]] = None
            with self.subTest(path=path), self.assertRaises(ValueError):
                previous.compare(1, changed)
        changed = deepcopy(old)
        arm = changed["candidates"]["B0"]
        arm["delivered"] = dict(reversed(list(arm["delivered"].items())))
        self.assertEqual(old, changed)
        with self.assertRaises(ValueError):
            previous.compare(1, changed)
        with self.assertRaises(ValueError):
            previous.compare(2, old)
