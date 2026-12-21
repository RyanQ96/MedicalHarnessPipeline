"""Blinded dispatch and exact reply replay. Owner creates roster; admin handles one pass only."""

from pathlib import Path
import argparse, os, secrets
from collections import defaultdict
from scripts import directional_eval as ev, d1_ballot as ballot
from scripts.benchmark_registry import ROOT, encode, check, file_hash
from medharness import benchmark_metrics as b


def lock(home, name):
    return b._read_lock(home / (name + ".lock"))


def packet(task, requests):
    return {
        "requests.jsonl": encode(requests),
        "task.txt": (task + "\n").encode(),
        "ballot.py": Path(ballot.__file__).read_bytes(),
    }


def partition(pool, mapping, families, task, size=6):
    groups = defaultdict(set)
    for uid, keys in mapping.items():
        groups[families[uid]].add(keys[task])
    check(
        set(pool) == set().union(*groups.values()) and sum(map(len, groups.values())) == len(pool),
        "unresolved shared family",
    )
    cartons = [[] for _ in range(max(max(map(len, groups.values())), (len(pool) + size - 1) // size))]
    for family, ids in sorted(groups.items(), key=lambda v: (-len(v[1]), v[0])):
        for pack, rid in zip(sorted(cartons, key=len), sorted(ids)):
            pack.append(rid)
    check(all(0 < len(v) <= size for v in cartons), "batch size")
    return [sorted(v) for v in cartons]


def packets(home, stage, pin):
    study = lock(home.parent, "study")
    families = study["families"]
    m = lock(home, "manifest")
    check(
        study["answers"] == m["answers"]
        and study["gold"] == m["gold"]
        and study["scorer"] == ev.protocol() == m["protocol"],
        "study changed",
    )
    check(set(families) == {x["qid"] for x in m["cases"]}, "family roster changed")
    if stage == "units":
        record = m
        inventory = None
    else:
        record = lock(home, "freeze")
        check(
            record["manifest"] == m["sha256"] and record["protocol"] == ev.protocol(), "freeze changed"
        )
        inventory = {u: record["units"][v["units"]] for u, v in m["mapping"].items()}
    check(record["sha256"] == pin, "wrong stage pin")
    pools = ev._replay(home, record, m["cases"], inventory)
    return [
        (task, ids, packet(task, [pool[k] for k in ids]))
        for task, pool in pools.items()
        for ids in partition(pool, record["mapping"], families, task)
    ]


def stage_rooms(home, stage, pin):
    os.umask(0o077)
    roster = []
    data = packets(home, stage, pin)
    for task, ids, files in data:
        location = ROOT.parent / ("blind-" + secrets.token_hex(10))
        roster.append(
            dict(task=task, ids=ids, path=str(location), hashes={k: b._sha(v) for k, v in files.items()})
        )
    rec = b._seal(
        home / (stage + ".rooms.lock"),
        dict(
            source=pin,
            admin=file_hash(Path(__file__)),
            study=lock(home.parent, "study")["sha256"],
            rooms=roster,
        ),
    )
    for r, (_, _, files) in zip(roster, data, strict=True):
        path = Path(r["path"])
        path.mkdir(mode=0o700)
        for k, v in files.items():
            b._publish(path / k, v)
    return dict(pin=rec["sha256"], rooms=[(r["task"], r["path"], len(r["ids"])) for r in roster])


def verify(home, stage, pin, receipts):
    rec = lock(home, stage + ".rooms")
    check(
        rec["sha256"] == pin
        and rec["admin"] == file_hash(Path(__file__))
        and rec["study"] == lock(home.parent, "study")["sha256"],
        "roster drift",
    )
    data = packets(home, stage, rec["source"])
    by_task = defaultdict(list)
    seen = set()
    for row, reply, (task, ids, files) in zip(rec["rooms"], receipts, data, strict=True):
        p = Path(row["path"])
        check(not p.is_symlink() and row["ids"] == ids and row["task"] == task, "room mismatch")
        check(
            reply.keys() == {"reader", "path", "raw", "votes"}
            and reply["path"] == str(p)
            and len(reply["reader"]) == 36
            and reply["reader"] not in seen,
            "missing or reused reader",
        )
        seen.add(reply["reader"])
        check(row["hashes"] == {k: b._sha(v) for k, v in files.items()}, "packet drift")
        for k, h in {
            **row["hashes"],
            "my.json": reply["raw"],
            "judgments.jsonl": reply["votes"],
        }.items():
            f = p / k
            check(
                f.is_file() and not f.is_symlink() and f.stat().st_nlink == 1 and file_hash(f) == h,
                "room file changed " + k,
            )
        out = ballot.expand(task, list(b._rows(files["requests.jsonl"])), (p / "my.json").read_bytes())
        check(b._sha(out) == reply["votes"], "vote replay failure")
        by_task[task].extend(b._rows(out))
    return {task: encode(sorted(rows, key=lambda x: x["request_id"])) for task, rows in by_task.items()}


def collect(home, stage, pin):
    receipt = home / (stage + ".receipts.json")
    received = b._loads(receipt.read_bytes())
    blobs = verify(home, stage, pin, received)
    rec = b._seal(
        home / (stage + ".returned.lock"),
        dict(
            pin=pin,
            receipts=received,
            raw=file_hash(receipt),
            files={k: b._sha(v) for k, v in blobs.items()},
        ),
    )
    for k, v in blobs.items():
        b._publish(home / (k + ".votes.jsonl"), v)
    resp = dict(returned=rec["sha256"])
    if stage == "units":
        f = ev.freeze(home, lock(home, "manifest")["sha256"], home / "units.votes.jsonl")
        resp.update(stage_rooms(home, "votes", f["sha256"]))
    return resp


def replay(home, stage, pin):
    rec = lock(home, stage + ".returned")
    check(
        rec["sha256"] == pin and rec["raw"] == file_hash(home / (stage + ".receipts.json")),
        "changed receipt",
    )
    files = verify(home, stage, rec["pin"], rec["receipts"])
    for k, v in files.items():
        check(
            v == (home / (k + ".votes.jsonl")).read_bytes() and rec["files"][k] == b._sha(v),
            "changed votes",
        )
    if stage == "units":
        m = lock(home, "manifest")
        pool = ev._replay(home, m, m["cases"])["units"]
        check(
            b._ingest(home / "units.votes.jsonl", pool) == lock(home, "freeze")["units"],
            "changed inventory",
        )
    return [r["reader"] for r in rec["receipts"]]


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command", choices=["stage", "collect"])
    p.add_argument("home", type=Path)
    p.add_argument("phase", choices=["units", "votes"])
    p.add_argument("pin")
    a = p.parse_args()
    print(b._json((stage_rooms if a.command == "stage" else collect)(a.home, a.phase, a.pin)))
