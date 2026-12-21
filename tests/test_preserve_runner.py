"""Offline CLI-shaped baselines and public, scripted responses only."""

from pathlib import Path
import json
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from medharness import export
from scripts import preserve_runner as runner
from scripts.p5_blind import seal, signature
from tests.test_preserve_arms import Backend
from tests.test_report_contract import sample


def archive(path, n=2, failed=()):
    dataset = path / "source"
    root = dataset / "original"
    cli = root / "run"
    cfg = dict(team_id="test", submission_id="a", export={"citation_field": "record_id"})
    assets = dict(merged=runner.source.MERGED, baseline=runner.source.BASELINE, runtime=signature(cfg))
    seal(root / "closed.json", {})
    seal(root / "cli_done.json", {})
    records, answers, errors = [], [], []
    for i in range(1, n + 1):
        state = sample()
        state.qid = str(i)
        state.question += f" Setting {i}."
        state.events.insert(0, dict(stage="plan"))
        records.append(runner.cli_line(dict(info_need_id=state.qid, info_need=state.question)))
        if i in failed:
            errors.append(runner.cli_line(dict(qid=state.qid)))
            row = export.empty_row(state.qid, state.question, "test", "a")
        else:
            row = export.render(state, "test", "a")
            seal(cli / "traces" / f"{i}.json", dict(state.to_json(), cost={}, verbatim_issues=[]))
        answers.append(runner.cli_line(row))
    seal(
        cli / "manifest.json",
        dict(
            config=cfg, errors=len(failed), n=n, plans_from=None, git=dict(commit=runner.source.BASELINE)
        ),
    )
    (cli / "answers.jsonl").write_bytes(b"".join(answers))
    (cli / "errors.jsonl").write_bytes(b"".join(errors))
    (dataset / "questions.jsonl").write_bytes(b"".join(records))
    assets["inputs"] = runner.source.digest(dataset / "questions.jsonl")
    seal(dataset / "assets.json", assets)
    seal(
        dataset / "plan.json",
        dict(
            n=n,
            inputs=runner.source.digest(dataset / "questions.jsonl"),
            assets=signature(assets),
            code=runner.UPSTREAM,
        ),
    )
    seal(
        dataset / "original.lock",
        {str(f.relative_to(root)): runner.source.digest(f) for f in root.rglob("*") if f.is_file()},
    )
    return runner.Upstream(
        dataset,
        runner.source.digest(dataset / "original.lock"),
        runner.source.digest(dataset / "plan.json"),
    )


def prepare(path, mode="dev", n=2, failed=(), subset=None):
    up = archive(path, n, failed)
    out = path / "run"
    indices = subset or list(range(1, n + 1))
    plan = dict(
        mode=mode,
        budget=runner.reserve(indices, mode),
        panel=[runner.item_lock(i, *up.item(i), up.field) for i in indices],
    )
    seal(out / "plan.json", plan)
    return up, out, plan


class Service:
    """Script the boundary immediately after parsing. Never start a server."""

    def __init__(self, errors=None):
        self.data = Backend(errors)
        self.lifetimes = []

    def __call__(self, model, number, out, job):
        self.lifetimes.append(model)

        def send(label, raw, body):
            assert body["model"] == model
            result = self.data.send(label, raw)
            meta = dict(
                ok=result["value"] is not None,
                model=model,
                finish=result["finish"],
                prompt=result["prompt"],
                completion=result["completion"],
                http_status=200,
            )
            if not meta["ok"]:
                meta["error"] = "truncated"
            return dict(meta=meta, value=result["value"])

        return job(send)


class Dispatch(unittest.TestCase):
    def run_live(self, args, service=None):
        service = service or Service()
        with patch.object(runner, "guarded", side_effect=service):
            runner.execute(*args, live=True)
        self.assertEqual(service.lifetimes, [runner.QWEN, runner.GPT])
        return service

    def test_four_arm_output_checks_costs_and_single_replay(self):
        with TemporaryDirectory() as folder:
            args = prepare(Path(folder))
            up, out, plan = args
            s = self.run_live(args)
            self.assertEqual(len(s.data.physical), 18)
            result = runner.load(out / "results.lock")
            self.assertEqual(result["physical"]["attempts"], 18)
            self.assertEqual(result["physical"]["reserved"], 49152)
            self.assertEqual(result["physical"]["prompt"], 180)
            self.assertEqual(result["physical"]["completion"], 90)
            self.assertEqual(
                (out / "O/answers.jsonl").read_bytes(), (up.root / "run/answers.jsonl").read_bytes()
            )
            for arm in ("O", "B0", "B2", "P"):
                self.assertEqual(len((out / arm / "answers.jsonl").read_bytes().splitlines()), 2)
            original = runner.load(out / "items/1/output.json")
            self.assertEqual(original["item"]["state"], signature(vars(up.item(1)[0])))
            self.assertEqual(
                original["candidates"]["P"]["outcome"]["first_draft"],
                original["candidates"]["B0"]["outcome"]["candidate"],
            )
            with patch.object(runner, "guarded", side_effect=AssertionError):
                runner.execute(*args)
                runner.execute(up, out, runner.load(out / "plan.json"), only=2)
                with self.assertRaises(ValueError):
                    runner.execute(*args, live=True)
            self.assertEqual(runner.load(out / "results.lock"), result)

    def test_two_arm_subset_and_empty_failure(self):
        with TemporaryDirectory() as folder:
            args = prepare(Path(folder), mode="release", n=3, failed=(3,), subset=[2, 3])
            up, out, _ = args
            s = self.run_live(args)
            self.assertEqual(
                list(s.data.physical), ["2.shared.write", "2.P.complete", "2.P.local", "2.P.whole"]
            )
            self.assertEqual(runner.load(out / "results.lock")["physical"]["reserved"], 10240)
            self.assertFalse((out / "B2").exists())
            self.assertEqual(
                (out / "P/answers.jsonl").read_bytes().splitlines()[-1], up.answers[2].rstrip()
            )
            runner.execute(*args, only=3)
            with self.assertRaises(ValueError):
                runner.execute(*args, only=1)

    def test_truncated_shared_attempt_no_other_calls(self):
        with TemporaryDirectory() as folder:
            args = prepare(Path(folder), n=1)
            service = Service({("shared", "write"): dict(finish="length", value=None)})
            self.run_live(args, service)
            root = args[1]
            self.assertEqual(len(service.data.physical), 1)
            self.assertEqual(runner.load(root / "results.lock")["physical"]["errors"], 1)
            for a in ("B0", "B2", "P"):
                self.assertEqual(
                    (root / a / "answers.jsonl").read_bytes(), (root / "O/answers.jsonl").read_bytes()
                )
            runner.execute(*args)

    def test_drift_never_dispatches(self):
        for name in (
            "items/1/calls/1.shared.write.request",
            "items/1/calls/1.P.local.json",
            "items/1/generation.lock",
            "items/1/output.json",
            "P/answers.jsonl",
            "results.lock",
        ):
            with self.subTest(name=name), TemporaryDirectory() as folder:
                args = prepare(Path(folder), n=1)
                self.run_live(args)
                target = args[1] / name
                target.write_bytes(target.read_bytes() + b" ")
                with self.assertRaises(ValueError):
                    runner.execute(*args)

    def test_bad_trace_and_unexpected_failures(self):
        with TemporaryDirectory() as folder:
            args = prepare(Path(folder), n=1)
            (args[0].root / "run/traces/1.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                args[0].item(1)
        with TemporaryDirectory() as folder:
            args = prepare(Path(folder), n=1)
            with self.assertRaises(TimeoutError):
                self.run_live(args, Service({("B2", "local"): TimeoutError()}))
            self.assertTrue((args[1] / "failure.json").exists())
            with self.assertRaises(ValueError):
                runner.execute(*args, live=True)

    def test_invalid_ordinal_selection(self):
        for raw in ["0", "1,1", "2,1", "3", ""]:
            with self.assertRaises(ValueError):
                runner.labels(raw, 2)

    def test_failure_does_not_allow_partial_resubmission(self):
        with TemporaryDirectory() as folder:
            up, out, plan = args = prepare(Path(folder))
            service = Service()
            send = service.data.send

            def interrupt(label, raw):
                if label == "2.P.local":
                    raise TimeoutError()
                return send(label, raw)

            service.data.send = interrupt
            with self.assertRaises(TimeoutError):
                self.run_live(args, service)
            with patch.object(runner, "guarded", side_effect=AssertionError):
                runner.execute(up, out, runner.load(out / "plan.json"), only=1)
                with self.assertRaises(ValueError):
                    runner.execute(*args, only=2)
                with self.assertRaises(ValueError):
                    runner.execute(*args)
                with self.assertRaises(ValueError):
                    runner.execute(*args, live=True)

    def test_context_skip_is_reserved_but_not_dispatched(self):
        self.assertEqual(
            runner.totals(
                [
                    dict(
                        reserved=2048,
                        calls={"test": dict(error="context_limit", prompt=None, completion=None)},
                    )
                ]
            ),
            dict(
                attempts=1,
                dispatch_attempts=0,
                context_skips=1,
                errors=1,
                prompt=0,
                completion=0,
                unknown_usage=1,
                reserved=2048,
            ),
        )

    def test_sealed_run_or_one_item_rejects_changed_outer_lock(self):
        with TemporaryDirectory() as folder:
            args = prepare(Path(folder), n=1)
            self.run_live(args)
            lock = args[1] / "results.lock"
            lock.write_bytes(lock.read_bytes() + b" ")
            with self.assertRaises(ValueError):
                runner.execute(*args, only=1)
