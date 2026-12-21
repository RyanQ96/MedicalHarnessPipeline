"""Verify independent census of final delivered rows. D1 transfer cannot start from an unpassed screen."""

from collections import Counter
import os
from pathlib import Path
from medharness import benchmark_metrics as b, export
from scripts import (
    b1_intake as bi,
    b1_execution_close as close,
    d1_admin as admin,
    d1_qualification as qa,
    directional_eval as ev,
)
from scripts.benchmark_registry import ROOT, file_hash, check, encode, unpack

CENSUS = ROOT.parent / "d1-variants-127b17f6/dev-manifest.json"
SHA = "725feca9f53d79aa8e861de2b2a009c5729f086797fde237644b1ba3d200954a"
HOME = ROOT / "data/assessment/D1-transfer"


def source_docs(a, docs):
    result = {}
    for ref in a["references"]:
        ident = ref["record_id"]
        key = ref["reference_id"]
        selected = [d for d in docs.values() if export.record_id(d) == ident]
        check(len(selected) == 1 and key not in result, "source identity mismatch")
        result[key] = {
            k: selected[0].get(k) for k in ("pmid", "pmcid", "title", "year", "authors", "journal")
        }
    return result


def census():
    manifest = bi.load(CENSUS, SHA)
    book = bi.load(bi.B1 / "manifest.json", bi.LOCK)
    check(
        file_hash(bi.B1 / "catalog.jsonl")
        == book["files"]["catalog.jsonl"]
        == manifest["catalog_sha"]["catalog.jsonl"],
        "catalog drift",
    )
    cross = {(r["arm"], r["qid"]): r for r in manifest["rows"]}
    seen = set()
    controls = {}
    check(len(cross) == len(manifest["rows"]) == 54 and len(manifest["runs"]) == 3, "wrong count")
    for run in manifest["runs"]:
        name = run["panel"][-1] + ":" + run["version"]
        batch, path, pin, plan = close.WRITERS[name]
        check(
            (batch, pin, plan, path, close.SOURCE[batch])
            == (
                run["panel"],
                run["complete_sha256"],
                run["plan_sha256"],
                Path(run["root"]),
                run["upstream_sha256"],
            ),
            "unrecognized run",
        )
        origin = close.M / "preserve" / batch
        pack, stats, files = bi.intake(origin, path, batch, pin, close.SOURCE[batch], plan)
        check(
            pack["signed"]["results"] == run["results_sha256"] and files.keys() == run["files"].keys(),
            "result mismatch",
        )
        for slot, f in files.items():
            item = run["files"][slot]
            arm = run["version"] if slot == "P" else slot
            check(
                item["arm"] == arm and item["path"] == str(f) and item["sha256"] == file_hash(f),
                "file mismatch",
            )
            if arm not in ("P", "P1"):
                check(
                    controls.setdefault((batch, arm), item["sha256"]) == item["sha256"],
                    "nonidentical control bytes",
                )
            check(item["use"] == (run["version"] == "P1" or slot == "P"), "wrong slot inclusion")
            if not item["use"]:
                continue
            for i, line in enumerate(f.read_bytes().splitlines(keepends=True), 1):
                a = b._loads(line)
                qid = a["metadata"]["info_need_id"]
                r = cross[arm, qid]
                check(
                    (arm, qid) not in seen
                    and r["panel"] == batch
                    and r["line"] == i
                    and r["slot"] == slot,
                    "wrong slot",
                )
                check(
                    b._sha(line) == r["sha256"]
                    and b._digest(a) == r["payload_sha256"]
                    and b._sha(a["metadata"]["info_need"].encode()) == r["question_sha256"],
                    "wrong payload",
                )
                check(
                    (qid in stats["fallbacks"][slot]) == r["fallback_to_O"]
                    and len(a["sentences"]) == r["sentences"]
                    and len(a["references"]) == r["papers"],
                    "wrong fallback or counts",
                )
                seen.add((arm, qid))
    check(
        seen == cross.keys()
        and Counter(a for a, _ in seen) == {"O": 12, "B0": 12, "B2": 12, "P1": 12, "P": 6},
        "matrix incomplete",
    )
    return dict(
        sha=SHA,
        n=len(seen),
        unique_payloads=len({r["payload_sha256"] for r in cross.values()}),
        fallbacks=sum(r["fallback_to_O"] for r in cross.values()),
        empty=sum(not r["sentences"] for r in cross.values()),
    )


def transfer_inputs():
    batch, path, pin, plan = close.WRITERS["A:P"]
    source = close.M / "preserve" / batch
    packet, stats, files = bi.intake(source, path, batch, pin, close.SOURCE[batch], plan)
    ledger = bi.load(source / "original.lock", close.SOURCE[batch])
    catalog = {r["qid"]: r for r in unpack((bi.B1 / "catalog.jsonl").read_bytes()) if r["role"] == batch}
    check(
        file_hash(bi.B1 / "catalog.jsonl")
        == bi.load(bi.B1 / "manifest.json", bi.LOCK)["files"]["catalog.jsonl"],
        "wrong catalog",
    )
    arms = {k: unpack(v.read_bytes()) for k, v in files.items()}
    gold = unpack((bi.B1 / batch / "gold.jsonl").read_bytes())
    key = {}
    family = {}
    answers = []
    targets = []
    for i, g in enumerate(gold):
        q = g["qid"]
        tf = "run/traces/" + q + ".json"
        docs = bi.load(source / "original" / tf, ledger[tf])["docs"]
        check(not g["excluded_nuggets"] and len(g["nuggets"]) == 4, "unexpected reference scope")
        for arm, arr in arms.items():
            a = arr[i]
            uid = b._digest(["D1-real-A", q, arm])
            check(a["metadata"]["info_need_id"] == q, "order drift")
            bound = source_docs(a, docs)
            projection = ev.project(a, g["question"], bound)
            family[uid] = q
            key[uid] = dict(
                q=q,
                arm=arm,
                raw=b._digest(a),
                fallback=q in stats["fallbacks"][arm],
                presentation=b._digest([q, projection, g["nuggets"], g["conflicts"]]),
            )
            answers.append(dict(a, metadata=dict(a["metadata"], info_need_id=uid)))
            targets.append(dict(g, qid=uid, source_docs=bound, cca=catalog[q]["cca"]))
    check(
        len(key) == 24 and len({v["presentation"] for v in key.values()}) == 20,
        "wrong transfer denominator",
    )
    return (
        encode(answers),
        encode(targets),
        dict(
            families=family,
            signed=packet["signed"],
            mapping=key,
            scorer=ev.protocol(),
            impl=file_hash(Path(__file__)),
            census=SHA,
        ),
    )


def passed(pin):
    rec = admin.lock(qa.src.H, "screen")
    check(rec.pop("sha256") == pin, "unknown qualification")
    check(
        rec["may_transfer"] and b._json(qa.screen(rec["pins"])) == b._json(rec),
        "D1-Q failed, disputed or not reproducible",
    )
    return rec


def stage(pin):
    os.umask(0o077)
    passed(pin)
    print(census())
    a, g, meta = transfer_inputs()
    HOME.mkdir(mode=0o700, exist_ok=False)
    b._publish(HOME / "answers.jsonl", a)
    b._publish(HOME / "gold.jsonl", g)
    study = b._seal(
        HOME / "study.lock", dict(meta, qualification=pin, answers=b._sha(a), gold=b._sha(g))
    )
    print("study", study["sha256"])
    for rep in qa.REPS:
        h = HOME / rep
        m = ev.prepare(HOME / "answers.jsonl", HOME / "gold.jsonl", h, "D1-real-high-" + rep)
        r = admin.stage_rooms(h, "units", m["sha256"])
        print(rep, r["pin"], [z[2] for z in r["rooms"]])
