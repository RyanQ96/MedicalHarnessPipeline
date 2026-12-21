"""One locked upstream shard. Offline replay is the default way to inspect a run."""

from argparse import ArgumentParser
from dataclasses import fields
from hashlib import sha256
import json
import os
from pathlib import Path
import psutil
from time import time
from unittest.mock import patch

from medharness import export
from medharness.pipeline import State
from scripts import full_writer_inputs as source
from scripts import full_writer_service as services
from scripts import preserve_arms as writer
from scripts.p1_reuse import Previous
from scripts import writer_delivery_run as transport
from scripts.p5_blind import line, load, require, seal, signature, unique, write
from scripts.p5m_settings import QWEN, GPT
from scripts.preserve_upstream import tools, verify_source

PORTS = {QWEN: 31381, GPT: 31382}
UUID = "GPU-a46a2191-81d1-e825-0f8d-5c74a20b9795"
LOCK = source.PAPER / "p1.sha256"
VERSION = "P1"
# A completed dev panel can never be dispatched as a fresh draft by this runner.
REUSE_ONLY = {
    "dd663d10108e0baa5ce05bab61cd22fcd222a7afd299a271453c593d37662c4e": "913c7d44f3fe9850bf5315e07285cf69418d9d85ead952f0de88f77891b909af"
}
UPSTREAM = "c3170ed3488a4684f18c8c4b97d4fedaf172c15955e2a881e897f2ebf87f3ab2"
LIMITS = {"dev": (9, 24576), "release": (4, 10240)}


def encode(value):
    # Preserve the parsed public reply's field order. Only manifests use sorted keys.
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def cli_line(answer):
    return (json.dumps(answer, ensure_ascii=False, allow_nan=False) + "\n").encode()


def labels(raw, n):
    if raw is None:
        return list(range(1, n + 1))
    ids = [int(v) for v in raw.split(",")]
    require(ids == sorted(set(ids)) and ids and 1 <= ids[0] <= ids[-1] <= n, "Bad one-based ordinals")
    return ids


def verify_code(code):
    verify_source(UPSTREAM)
    require(source.digest(LOCK) == code, "Writer code lock")
    for row in LOCK.read_text().splitlines():
        want, name = row.split()
        require(source.digest(source.HERE / name) == want, "Source changed: " + name)


def verify_file(root, files, name):
    p = root / name
    require(
        not p.is_symlink() and p.resolve().is_relative_to(root.resolve()) and source.digest(p) == files[name],
        "State or original drift",
    )
    return p


class Upstream:
    """Bind the exact CLI export to the complete terminal State, including failures."""

    def __init__(self, path, lock, up_plan):
        self.root = path / "original"
        require(
            source.digest(path / "original.lock") == lock and source.digest(path / "plan.json") == up_plan,
            "Wrong original or plan lock",
        )
        self.lock = lock
        self.plan = load(path / "plan.json")
        self.files = load(path / "original.lock")
        require("failure.json" not in self.files and self.plan["code"] == UPSTREAM, "Incomplete original")
        for name in (
            "closed.json",
            "cli_done.json",
            "run/errors.jsonl",
            "run/manifest.json",
            "run/answers.jsonl",
        ):
            verify_file(self.root, self.files, name)
        manifest = load(self.root / "run/manifest.json")
        self.config = manifest["config"]
        assets = load(path / "assets.json")
        self.assets = assets
        require(
            signature(assets) == self.plan["assets"]
            and signature(self.config) == assets["runtime"]
            and manifest["git"]["commit"] == assets["baseline"] == source.BASELINE
            and assets["merged"] == source.MERGED
            and manifest["plans_from"] is None
            and not self.config.get("full_writer", {}).get("enabled"),
            "Different original",
        )
        raw = (path / "questions.jsonl").read_bytes()
        require(sha256(raw).hexdigest() == self.plan["inputs"] == assets["inputs"], "Panel drift")
        self.questions = source.questions(raw)
        self.answers = (self.root / "run/answers.jsonl").read_bytes().splitlines(keepends=True)
        self.failed = {
            json.loads(r, object_pairs_hook=unique)["qid"]
            for r in (self.root / "run/errors.jsonl").read_bytes().splitlines()
        }
        require(
            len(self.questions) == len(self.answers) == self.plan["n"] == manifest["n"]
            and len(self.failed) == manifest["errors"]
            and self.failed <= {q["info_need_id"] for q in self.questions},
            "Upstream count mismatch",
        )
        self.field = self.config.get("export", {}).get("citation_field", "record_id")

    def item(self, i):
        q = self.questions[i - 1]
        qid, text = q["info_need_id"], q["info_need"]
        team, sub = self.config["team_id"], self.config["submission_id"]
        state = None
        if qid in self.failed:
            rendered = export.empty_row(qid, text, team, sub)
        else:
            data = load(verify_file(self.root, self.files, f"run/traces/{qid}.json"))
            state = State(**{f.name: data[f.name] for f in fields(State)})
            require(
                state.qid == qid
                and state.question == text
                and state.events
                and state.events[0]["stage"] == "plan"
                and not state.events[0].get("replay")
                and not any(e["stage"].startswith("full_writer") for e in state.events),
                "Non-original state",
            )
            rendered = export.render(state, team, sub, self.field)
        require(cli_line(rendered) == self.answers[i - 1], "Original export bytes changed")
        return state, rendered


def item_lock(i, state, original, field):
    raw = writer._next(state, "P") if state is not None else None
    return dict(
        index=i,
        qid=original["metadata"]["info_need_id"],
        citation_field=field,
        state=signature(vars(state)) if state is not None else None,
        export=sha256(cli_line(original)).hexdigest(),
        write=sha256(raw).hexdigest() if raw is not None else None,
    )


def reserve(ids, mode):
    count, cap = LIMITS[mode]
    return dict(attempts=count * len(ids), completion=cap * len(ids))


def reuse_options(args):
    require((args.previous is None) == (args.previous_lock is None), "Incomplete replay source")
    if args.original in REUSE_ONLY:
        require(args.previous_lock == REUSE_ONLY[args.original], "Frozen draft required for this upstream")
    if args.previous is None:
        return None
    require(args.mode == "dev" and not args.ordinals, "Reuse the complete comparison panel")
    root = args.previous.resolve()
    require(not args.out.resolve().is_relative_to(root), "Do not write in the prior archive")
    return dict(directory=str(root), digest=args.previous_lock)


def previous(plan):
    old = plan.get("previous")
    if old is None:
        return None
    require(plan["version"] == VERSION and plan["mode"] == "dev", "Unknown reuse plan")
    return Previous(Path(old["directory"]), old["digest"], plan["original"], plan["up_plan"], plan["panel"])


def configure(args):
    verify_code(args.code)
    reuse = reuse_options(args)
    require(writer._REVISIONS["P"] == "preserve_explicit", "Wrong P slot")
    up = Upstream(args.source, args.original, args.up_plan)
    out = args.out.resolve()
    require(
        out.is_relative_to(source.HERE / "data")
        and out != source.HERE / "data"
        and not out.is_relative_to(args.source.resolve()),
        "Separate data directory required",
    )
    create = args.stage == "prepare"
    if create:
        out.mkdir(mode=0o700, parents=True, exist_ok=False)
    if args.stage == "replay":
        require(source.digest(out / "plan.json") == args.plan, "Writer plan mismatch")
        plan = load(out / "plan.json")
        require(
            plan["code"] == args.code
            and plan["original"] == args.original
            and plan["up_plan"] == args.up_plan
            and plan["mode"] == args.mode
            and plan["version"] == VERSION
            and plan["previous"] == reuse,
            "Replay input mismatch",
        )
        return up, out, plan
    ids = labels(args.ordinals, len(up.questions))
    require(not (out / "start.lock").exists() and not (out / "results.lock").exists(), "Run already started")
    # CPU inspection uses the supervisor's child environment and local files only.
    with patch.object(source, "DATA", out):
        spec = tools()
    require(spec == up.plan["tools"] and source.resources() == up.assets["resources"], "Changed runtime")
    plan = dict(
        original=args.original,
        up_plan=args.up_plan,
        mode=args.mode,
        code=args.code,
        version=VERSION,
        revision=writer._REVISIONS["P"],
        previous=reuse,
        budget=(
            reserve(ids, args.mode)
            if reuse is None
            else dict(attempts=3 * len(ids), completion=8192 * len(ids))
        ),
        tools=spec,
        ports=PORTS,
        panel=[item_lock(i, *up.item(i), up.field) for i in ids],
    )
    previous(plan)
    seal(out / "plan.json", plan, not create)
    digest = source.digest(out / "plan.json")
    if not create:
        require(args.plan == digest, "Requires exact Writer plan")
    print("Writer plan", digest, "count", len(ids), "budget", plan["budget"], flush=True)
    return up, out, plan


class Book:
    """One physical ledger per question, reused by the second stage without contacting Qwen."""

    def __init__(self, folder, item, mode, phase, submit=None, reuse=False):
        self.reuse = reuse
        self.folder, self.item, self.mode, self.phase = folder, item, mode, phase
        self.submit = submit
        self.calls = transport.Calls(
            folder / "calls", {"requests": {f"{item['index']}.shared.write": item["write"]}}
        )
        self.writer_caps = None if phase == "write" else load(folder / "generation.lock")

    def __call__(self, label, raw):
        number, arm, tag = label.split(".")
        writing = tag in ("write", "complete")
        require(
            int(number) == self.item["index"]
            and (
                arm == "shared"
                if tag == "write"
                else arm in (("P",) if self.mode == "release" else writer.ARMS)
            ),
            "Unexpected request",
        )
        require(writing or self.phase == "admit", "Unexpected admission")
        physical = self.submit if (self.phase == "write") == writing else None
        if self.reuse:
            # A replay never obtains a sending callback, even if files are missing.
            if arm != "P":
                physical = None
            else:
                require(tag in ("complete", "local", "whole"), "Forbidden new request")
        if tag == "complete":
            self.calls.locked["requests"][label] = sha256(raw).hexdigest()
        if self.writer_caps is not None:
            prefix = {k: v for k, v in self.calls.seen.items() if k.endswith((".write", ".complete"))}
            if writing:
                require(self.writer_caps[label]["request"] == sha256(raw).hexdigest(), "Unfrozen revision")
            else:
                require(prefix == self.writer_caps, "Generation incomplete")
        limit, cap = LIMITS[self.mode]
        require(
            len(self.calls.seen) < limit
            and self.calls.cap + transport.P.CAP["write" if writing else tag] <= cap,
            "Physical limit",
        )
        value = self.calls.apply(label, raw, physical)
        if self.writer_caps is not None and writing:
            require(self.writer_caps[label] == self.calls.seen[label], "Archived Writer drift")
        return value

    def finish(self, check):
        generated = {k: v for k, v in self.calls.seen.items() if k.endswith((".write", ".complete"))}
        seal(self.folder / "generation.lock", generated, check or self.phase == "admit")
        if self.phase == "admit":
            expected = {f"{k}.{suffix}" for k in self.calls.seen for suffix in ("request", "start", "json")}
            root = self.folder / "calls"
            require(
                ({f.name for f in root.iterdir()} if root.exists() else set()) == expected,
                "Unexpected or missing receipts",
            )
            return dict(calls=self.calls.seen, order=list(self.calls.seen), reserved=self.calls.cap)


def totals(records):
    rows = [c for r in records for c in r["calls"].values()]
    return dict(
        attempts=len(rows),
        dispatch_attempts=sum(c["error"] != "context_limit" for c in rows),
        reserved=sum(r["reserved"] for r in records),
        prompt=sum(c["prompt"] or 0 for c in rows),
        completion=sum(c["completion"] or 0 for c in rows),
        unknown_usage=sum(c["prompt"] is None or c["completion"] is None for c in rows),
        errors=sum(c["error"] is not None for c in rows),
        context_skips=sum(c["error"] == "context_limit" for c in rows),
    )


def new_cost(record, reuse):
    if not reuse:
        return record
    calls = {name: c for name, c in record["calls"].items() if name.split(".")[1] == "P"}
    tags = [name.split(".")[2] for name in calls]
    require(
        len(tags) == len(set(tags)) and set(tags) <= {"complete", "local", "whole"}, "New attempt outside P1"
    )
    cap = sum(transport.P.CAP["write" if tag == "complete" else tag] for tag in tags)
    require(len(calls) <= 3 and cap <= 8192, "Supplemental budget")
    return dict(calls=calls, reserved=cap)


def stage(up, out, plan, phase, submit=None, only=None):
    old = previous(plan)
    replay = submit is None
    arms = writer.ARMS if plan["mode"] == "dev" else ("P",)
    records = {}
    lines = {key: [] for key in ("O", *arms)}
    for item in plan["panel"]:
        i = item["index"]
        if only is not None and i != only:
            continue
        folder = out / "items" / str(i)
        state, base = up.item(i)
        require(item_lock(i, state, base, up.field) == item, "State drift")
        if old is not None:
            old.stage_item(i, folder, check=replay or phase != "write")
        book = Book(folder, item, plan["mode"], phase, submit, reuse=old is not None)
        if phase == "write":
            writer.writings(i, state, arms, book)
            book.finish(replay)
            continue
        result = writer.evaluate(i, state, base, arms, book, citation_field=up.field)
        cost = book.finish(replay)
        if old is not None:
            old.compare(i, result)
        new = new_cost(cost, old is not None)
        receipt = dict(
            item=json.loads(line(item)),
            **result,
            physical=totals([new]),
            version=VERSION,
            logical_with_reuse=totals([cost]),
        )
        file = folder / "output.json"
        write(file, encode(receipt), replay)
        records[str(i)] = dict(
            **cost,
            output=source.digest(file),
            generation=source.digest(folder / "generation.lock"),
            version=VERSION,
            fresh=list(new["calls"]),
            physical=totals([new]),
        )
        seal(
            folder / "item.lock",
            dict(plan=source.digest(out / "plan.json"), record=records[str(i)]),
            replay,
        )
        lines["O"].append(cli_line(result["original"]))
        for arm, row in result["candidates"].items():
            lines[arm].append(cli_line(row["delivered"]))
    if phase == "write":
        return
    require(records, "Ordinal outside batch")
    total = totals([new_cost(r, old is not None) for r in records.values()])
    if only is not None:
        if (out / "failure.json").exists():
            return total
        sealed = load(out / "results.lock")
        require(
            replay
            and sealed["plan"] == source.digest(out / "plan.json")
            and records[str(only)] == sealed["records"][str(only)],
            "Item replay drift",
        )
        position = next(j for j, r in enumerate(plan["panel"]) if r["index"] == only)
        for key, one in lines.items():
            require(
                (out / key / "answers.jsonl").read_bytes().splitlines(keepends=True)[position] == one[0],
                "Answer row drift",
            )
        return total
    hashes = {}
    for key, rows in lines.items():
        name = out / key / "answers.jsonl"
        write(name, b"".join(rows), replay)
        hashes[key] = source.digest(name)
    require(all(total[k] <= v for k, v in plan["budget"].items()), "Shard cap exceeded")
    seal(
        out / "results.lock",
        dict(
            plan=source.digest(out / "plan.json"),
            records=records,
            answers=hashes,
            physical=total,
            version=VERSION,
            previous=plan.get("previous"),
            logical_with_reuse=totals(records.values()),
        ),
        replay,
    )
    return total


def guarded(model, number, out, job):
    # Same pinned single-model transport and short, owned process group as delivery B2.
    with patch.object(transport, "OUT", out), patch.object(transport, "PORTS", PORTS):
        with patch.object(services, "PORTS", {model: PORTS[model]}):
            services.empty_ports()
        require(services.base._check_idle(PORTS[model]) == UUID, "GPU2 identity mismatch")

        def run(send):
            def checked(label, raw, body):
                require(body["model"] == model, "Invalid dispatch model")
                sample = services.measure()
                # Check the managed process tree even if a worker has a different PGID.
                directory = out / "service" / str(number) / ("q1" if model == QWEN else "g1")
                owner = load(directory / "start.json")["pid"]
                owned = {owner, *(p.pid for p in psutil.Process(owner).children(recursive=True))}
                services.verify(sample, UUID, services.FLOOR, owned)
                return send(label, raw, body)

            return job(checked)

        return transport.serve(model, number, run)


def execute(up, out, plan, live=False, only=None):
    require(not live or only is None, "Single-item replay is read-only")
    digest = source.digest(out / "plan.json")
    if live:
        require({p.name for p in out.iterdir()} == {"plan.json"}, "Previous or partial attempt")
        seal(out / "start.lock", dict(plan=digest, start=time()))
        try:
            for phase, model, num in [("write", QWEN, 1), ("admit", GPT, 2)]:
                guarded(model, num, out, lambda submit: stage(up, out, plan, phase, submit))
        except BaseException as exc:
            seal(out / "failure.json", dict(error=type(exc).__name__, at=time()))
            raise
        seal(out / "closed.json", dict(at=time()))
    require(load(out / "start.lock")["plan"] == digest, "Changed plan")
    if only is not None and (out / "failure.json").is_file():
        require((out / "items" / str(only) / "item.lock").is_file(), "No sealed item")
        report = stage(up, out, plan, "admit", only=only)
        print("Incomplete run. Replayed one sealed item only", report)
        return
    require((out / "closed.json").is_file() and not (out / "failure.json").exists(), "Incomplete run")
    total = stage(up, out, plan, "admit", only=only)
    summary = {
        name: source.digest(out / name) for name in ["plan.json", "start.lock", "closed.json", "results.lock"]
    }
    seal(out / "complete.lock", summary, not live)
    print(
        "Replayed",
        total,
        "results",
        summary["results.lock"],
        "complete",
        source.digest(out / "complete.lock"),
    )


def main():
    os.umask(0o077)
    parser = ArgumentParser()
    parser.add_argument("stage", choices=("prepare", "check", "dispatch", "replay"))
    parser.add_argument("--mode", choices=("dev", "release"), required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--original", required=True)
    parser.add_argument("--up-plan", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--code", required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--previous-lock")
    parser.add_argument("--plan")
    parser.add_argument("--ordinals")
    parser.add_argument("--only", type=int)
    args = parser.parse_args()
    require(
        (args.stage == "replay" or args.only is None) and (args.stage != "replay" or not args.ordinals),
        "Select planned items before generation, use --only for replay",
    )
    up, out, plan = configure(args)
    if args.stage in ("dispatch", "replay"):
        execute(up, out, plan, live=args.stage == "dispatch", only=args.only)


if __name__ == "__main__":
    main()
