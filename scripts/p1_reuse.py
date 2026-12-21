"""Read the sealed controls of a preserve_runner dev shard, without dispatching.

Only shared.write and B0/B2 receipts are transferable. The prior P shares the
outer manifest and output envelope but is never staged, compared, or returned.
"""

from hashlib import sha256
import json
from pathlib import Path

from scripts.p5_blind import line, require, unique, write


CODE = "457f59831730c73997ca2ceea70e48b6de3802fa1176861d951aa9fc939ce37b"
_CONTROLS = ("B0", "B2")
_FILES = {"request": "request", "start": "start", "json": "response"}


def _sha(raw):
    return sha256(raw).hexdigest()


def _read(path, digest):
    require(path.is_file() and not path.is_symlink(), "Missing or linked archive file")
    raw = path.read_bytes()
    require(_sha(raw) == digest, "Archive drift: " + path.name)
    return raw


def _parse(raw):
    return json.loads(raw, object_pairs_hook=unique)


def _dir(path):
    require(path.is_dir() and not path.is_symlink(), "Missing or linked archive directory")
    return path


def _encode(value):
    # Mirror preserve_runner.encode and cli_line, including dict insertion order.
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _export(answer):
    return (json.dumps(answer, ensure_ascii=False, allow_nan=False) + "\n").encode()


def _controls(result):
    return {arm: result["candidates"][arm] for arm in _CONTROLS}


def _fingerprint(result):
    controls = _controls(result)
    return _sha(_encode([result["original"], result["bindings"], controls]))


def _exports(result):
    return {"O": _export(result["original"]), **{
        arm: _export(row["delivered"]) for arm, row in _controls(result).items()
    }}


def _triplets(i, item, record, generation, output):
    """Derive the required transfer set from the control events, including failures."""
    calls = record["calls"]
    require(len(record["order"]) == len(calls) and set(record["order"]) == set(calls),
            "Previous call ledger mismatch")
    require(generation == {k: v for k, v in calls.items() if k.endswith((".write", ".complete"))},
            "Previous generation ledger mismatch")
    allowed = {f"{i}.shared.write", f"{i}.B2.complete"}
    allowed.update(f"{i}.{a}.{tag}" for a in _CONTROLS for tag in ("local", "whole"))
    expected = set()
    for arm, candidate in _controls(output).items():
        events = candidate["events"]
        require(len(events) == candidate["outcome"]["attempts"], "Previous event count mismatch")
        seen = set()
        for event in events:
            tag = event["stage"].removeprefix("full_writer_")
            label = f"{i}.{'shared' if tag == 'write' else arm}.{tag}"
            require(event["stage"] == "full_writer_" + tag and label in allowed
                    and label not in seen and label in calls
                    and calls[label]["request"] == event["request_sha256"],
                    "Control event mismatch")
            seen.add(label)
        require((f"{i}.shared.write" in seen) == (item["write"] is not None),
                "Control draft mismatch")
        expected.update(seen)
    require({k for k in calls if k not in {f"{i}.P.{t}" for t in ("complete", "local", "whole")}}
            == expected, "Unexpected control calls")
    if item["write"] is not None:
        require(calls[f"{i}.shared.write"]["request"] == item["write"], "Draft digest mismatch")
    return {label: calls[label] for label in sorted(expected)}


class Previous:
    """Validate a completed dev plan and pin its reusable bytes by immutable hashes."""

    def __init__(self, root: Path, digest: str, original: str, up_plan: str, panel: list):
        self.root = _dir(root).resolve()
        self._items = {}
        require(not (root / "failure.json").exists(), "Failed previous shard")
        outer = _parse(_read(root / "complete.lock", digest))
        require(set(outer) == {"plan.json", "start.lock", "closed.json", "results.lock"},
                "Wrong previous envelope")
        docs = {name: _parse(_read(root / name, h)) for name, h in outer.items()}
        plan, results = docs["plan.json"], docs["results.lock"]
        require(plan["mode"] == "dev" and plan["code"] == CODE
                and plan["original"] == original and plan["up_plan"] == up_plan
                and docs["start.lock"]["plan"] == results["plan"] == outer["plan.json"],
                "Different dev archive")
        require(panel and line(plan["panel"]) == line(panel), "Different state or panel")
        ids = [item["index"] for item in panel]
        require(all(type(i) is int and i > 0 for i in ids) and ids == sorted(set(ids))
                and set(results["records"]) == set(map(str, ids)), "Wrong previous ordinals")
        items = _dir(root / "items")
        answers = {arm: bytearray() for arm in ("O", *_CONTROLS)}
        for item in panel:
            i = item["index"]
            folder = _dir(items / str(i))
            record = results["records"][str(i)]
            wanted = dict(plan=outer["plan.json"], record=record)
            _read(folder / "item.lock", _sha((line(wanted) + "\n").encode()))
            generation = _parse(_read(folder / "generation.lock", record["generation"]))
            raw = _read(folder / "output.json", record["output"])
            output = _parse(raw)
            require(_encode(output) == raw and line(output["item"]) == line(item),
                    "Previous output does not bind this item")
            exports = _exports(output)
            require(_sha(exports["O"]) == item["export"], "Wrong original answer")
            for arm, row in exports.items():
                answers[arm].extend(row)
            calls = _triplets(i, item, record, generation, output)
            self._items[i] = (calls, _fingerprint(output), exports)
            self._files(i)
        for arm, expected in answers.items():
            raw = _read(_dir(root / arm) / "answers.jsonl", results["answers"][arm])
            require(raw == expected, "Previous CLI export drift")

    def _files(self, i):
        require(type(i) is int and i in self._items, "Ordinal outside previous shard")
        calls = self._items[i][0]
        files = {}
        if calls:
            src = _dir(_dir(_dir(self.root / "items") / str(i)) / "calls")
            for label, hashes in calls.items():
                for suffix, field in _FILES.items():
                    name = f"{label}.{suffix}"
                    files[name] = _read(src / name, hashes[field])
                ticket = _parse(files[label + ".start"])
                require(ticket["label"] == label and ticket["digest"] == hashes["request"],
                        "Wrong attempt ticket")
        return files

    def stage_item(self, i, folder: Path, check: bool):
        """Copy controls with exclusive creation, or compare them read-only beside new P."""
        files = self._files(i)
        target = folder / "calls"
        require(not folder.is_symlink() and not target.is_symlink()
                and not target.resolve().is_relative_to(self.root), "Unsafe reuse destination")
        if target.exists():
            _dir(target)
            if not check:
                require(not any(target.iterdir()), "Refusing to overwrite prior attempts")
        for name, raw in files.items():
            path = target / name
            if check:
                require(_read(path, _sha(raw)) == raw, "Restaged control drift")
            else:
                write(path, raw)

    def compare(self, i, result):
        """Compare all logical control records and actual JSONL rows after replay."""
        require(type(i) is int and i in self._items, "Ordinal outside previous shard")
        _, fingerprint, exports = self._items[i]
        require(_fingerprint(result) == fingerprint and _exports(result) == exports,
                "Changed original, binding, control candidate or CLI export")
