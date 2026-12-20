"""P7 execution layer. Offline checks by default. Live mode requires an explicit handoff."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from time import monotonic, time
from unittest.mock import patch
import os

from tokenizers import Tokenizer
from scripts import p6_service as supervisor, p7_transport as tx, p7_preflight, p7_writer as writer
from scripts import p7_readers
from scripts.p5m_serve import CACHE, QWEN, GPT, REVISIONS
from scripts.p5_blind import require, load, seal
from scripts.p7_inputs import PAPER, DATA, panel

SERVICES = DATA.resolve() / "service"
CALLS = DATA / "calls"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def frozen():
    require(digest(PAPER / "freeze.sha256") ==
            "4a76a0aa600dbd506837c48130b2de7cc206340c69918a42fd393014b17dc3d9", "P7 CPU lock")
    for kind in ("freeze", "transport"):
        for line in (PAPER / (kind + ".sha256")).read_text().splitlines():
            expected, name = line.split()
            require(digest(Path(name)) == expected, "Version drift in " + name)
    info = p7_preflight.freeze(check=True)
    rows = panel()
    for i, (p, _) in enumerate(rows, 1):
        bodies = writer.paired(p)
        for arm, raw in bodies.items():
            tx.check(QWEN, arm + ".write", raw, bodies)
            require(sha256(raw).hexdigest() == info["panel"][i - 1]["writer_sha256"][arm],
                    "POST commitment drift")
    return rows


def writer_paths():
    return [CALLS / str(i) / (arm + ".write." + ext)
            for i in range(1, 7) for arm in writer.schedule(i)[0] for ext in ("request", "start", "json")]


def hashes(paths):
    require(all(p.is_file() and not p.is_symlink() for p in paths), "Missing regular file")
    return {str(p): digest(p) for p in paths}


def writer_lock(rows, check):
    require((SERVICES / "1" / "complete.json").is_file(), "Writer service not closed")
    for i, (p, _) in enumerate(rows, 1):
        for arm, raw in writer.paired(p).items():
            tx.replay(CALLS / str(i), arm + ".write", raw)
    seal(DATA / "writers.lock", hashes(writer_paths()), check)


def walk(i, pair, dispatch=None):
    payload, private = pair
    writers = writer.paired(payload)
    used = []
    folder = CALLS / str(i)

    def replay(name, raw):
        require(name not in used, "Repeated event")
        used.append(name)
        if name.endswith(".write"):
            tx.check(QWEN, name, raw, writers)
        else:
            tx.check(GPT, name, raw, writers)
            if dispatch:
                dispatch(folder, name, raw, writers)
        return tx.replay(folder, name, raw)

    result = writer.execute(i, payload, private, replay)
    expected = {name + "." + ext for name in used for ext in ("request", "start", "json")}
    require(sorted(p.name for p in folder.iterdir()) == sorted(expected) and
            used == [e["name"] for e in result["events"]], "Unaccounted event")
    require(result["arms"]["R"]["raw_export"] == load(DATA / "inputs" / str(i) / "R_export.json"),
            "Changed control export")
    p7_readers.extract(payload, private, result["arms"])
    return dict(input=payload, result=result)


def stage(rows, number):
    require(number in (1, 2) and len(rows) == 6, "Wrong stage or panel")
    model = (QWEN, GPT)[number - 1]
    if number == 2:
        writer_lock(rows, True)
    start = monotonic()
    tokenizer = Tokenizer.from_file(str(CACHE / ("models--" + model.replace("/", "--"))
                                        / "snapshots" / REVISIONS[model] / "tokenizer.json"))
    physical = []
    with patch.object(supervisor, "BASE", SERVICES), patch.object(supervisor, "PORTS", tx.PORTS), \
            patch.object(supervisor, "STAGES", (QWEN, GPT)), supervisor.serving(model, number) as owner:
        def dispatch(folder, name, raw, writers):
            label = folder.name + "/" + name
            require(label not in physical and len(physical) < (12 if number == 1 else 36), "Exceeded calls")
            physical.append(label)
            tx.issue(folder, owner, model, tokenizer, name, raw, writers)

        for i, pair in enumerate(rows, 1):
            if number == 1:
                bodies = writer.paired(pair[0])
                for arm in writer.schedule(i)[0]:
                    raw = (DATA / "inputs" / str(i) / (arm + ".request")).read_bytes()
                    dispatch(CALLS / str(i), arm + ".write", raw, bodies)
            else:
                walk(i, pair, dispatch)
    elapsed = monotonic() - start
    if number == 1:
        require(len(physical) == 12, "Incomplete Writer pass")
        writer_lock(rows, False)
    print("Service closed", number, "attempts", len(physical), "seconds", round(elapsed, 1), flush=True)
    return dict(stage=number, elapsed=elapsed, order=physical)


def finish(rows, check):
    writer_lock(rows, True)
    require((SERVICES / "2" / "complete.json").is_file(), "Verifier not closed")
    order, usage = [[], []], []
    for i, pair in enumerate(rows, 1):
        record = walk(i, pair)
        for event in record["result"]["events"]:
            name = event["name"]
            order[0 if name.endswith(".write") else 1].append(f"{i}/{name}")
            usage.append(event)
        seal(DATA / "outputs" / f"{i}.json", record, check)
    require(order == [s["order"] for s in load(DATA / "wall.json")["stages"]] and
            len(usage) <= 48 and sum(e["cap"] for e in usage) <= 135168, "Physical order or cost drift")
    files = [DATA / f for f in ("writers.lock", "start.lock", "wall.json")]
    files += sorted(p for p in CALLS.glob("*/*") if p.is_file())
    files += sorted((DATA / "outputs").iterdir())
    require(len(files) == 9 + len(usage) * 3, "Unexpected run file")
    seal(DATA / "results.lock", hashes(files), check)
    print("Six outputs and real exports sealed", len(usage), "total attempts", flush=True)


def run(rows):
    require(not any(p.exists() for p in (CALLS, SERVICES, DATA / "outputs", DATA / "results.lock",
                                         DATA / "writers.lock", DATA / "wall.json")), "Not a fresh run")
    start = time()
    seal(DATA / "start.lock", dict(start=start, transport=digest(PAPER / "transport.sha256")))
    times = [stage(rows, i) for i in (1, 2)]
    seal(DATA / "wall.json", dict(start=start, elapsed=time()-start, stages=times))
    finish(rows, False)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("operation", choices=("preflight", "dispatch", "replay"), default="preflight", nargs="?")
    op = cli.parse_args().operation
    rows = frozen()
    if op == "preflight":
        print("Offline CPU verification passed. No services or models started.")
    elif op == "dispatch":
        run(rows)
    else:
        finish(rows, True)
