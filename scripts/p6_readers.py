"""Independent P6.v1 private handoff, with one-way ballot locks."""

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from scripts import p5_blind as blind, p5m_packets, p6_io
from scripts.p5_blind import require
from scripts.p5_metrics import evaluate

PANEL = Path("docs/results/p6/panel.json")
PIN = "eb1365d72a15b182c2cd3f3e105c5707c9ce0d6796142ba615e00094ef79a5fe"
ARMS = ("R", "A", "B", "R_post", "A_post", "B_post", "C_raw", "C_delivered")


def _extract(payload, result):
    sources, arms, correction = payload["sources"], result["arms"], result["correction"]
    require(set(arms) in ({"R", "A", "B"}, {"R", "A", "B", "C"}), "Unexpected execution arms")
    findings = {f["id"]: f for f in payload["findings"]}
    selected = [{k: findings[i][k] for k in ("text", "source_ids")} for i in payload["selected"]]
    require(arms["R"]["raw"] == p6_io.normalize(selected, sources)[0], "Changed selection control")
    rows = {}
    for label, arm in arms.items():
        raw, post = arm["raw"], arm["post"]
        require(raw == [] or raw == p6_io.normalize(raw, sources)[0], "Invalid raw answer")
        require(isinstance(post, list), "Invalid admission")
        if "final_indices" in arm:
            ids = arm["final_indices"]
            require(isinstance(ids, list) and all(type(i) is int and 1 <= i <= len(raw) for i in ids)
                    and ids == sorted(set(ids)) and [raw[i - 1] for i in ids] == post,
                    "Admission index drift")
        else:
            pending = iter(raw)
            require(all(row in pending for row in post), "Post answer must preserve original rows")
        if label != "C":
            rows[label], rows[label + "_post"] = raw, post
    base = rows["B_post"]
    require(correction["raw"] == (arms["C"]["raw"] if "C" in arms else base), "Correction input drift")
    delivered = correction.get("state") == "delivered"
    require(not delivered or "C" in arms, "Missing admitted correction")
    require(correction["delivered"] == (arms["C"]["post"] if delivered else base), "Delivery drift")
    rows.update(C_raw=correction["raw"], C_delivered=correction["delivered"])
    return dict(question=payload["question"],
                arms={k: dict(sentences=rows[k], sources=sources) for k in ARMS})


def _inputs(folder):
    raw = PANEL.read_bytes()
    require(sha256(raw).hexdigest() == PIN, "P6 panel drift")
    info = json.loads(raw, object_pairs_hook=blind.unique)
    paths = [folder / f"{n}.json" for n in range(1, 7)]
    require(set(folder.iterdir()) == set(paths) and all(p.is_file() and not p.is_symlink() for p in paths),
            "Require exactly six regular P6 outputs")
    items, payloads, hashes = [], [], []
    for path, entry in zip(paths, info["panel"], strict=True):
        data = path.read_bytes()
        record = json.loads(data, object_pairs_hook=blind.unique)
        payload = record["input"]
        require(blind.signature(payload) == entry["input_sha256"]
                and blind.qhash(payload["question"]) == entry["question_sha256"], "Unexpected input")
        items.append(_extract(payload, record["result"]))
        payloads.append(payload)
        hashes.append(sha256(data).hexdigest())
    require(blind.signature(payloads) == info["inputs_sha256"], "P6 input aggregate drift")
    return items, hashes


def _deliver(admin, chambers, stage, check):
    name = {"phase1": "first", "phase2": "second"}[stage]
    names = {"instructions.md"} | {f"item-{i:02}.txt" for i in range(1, 7)}
    for reader in blind.READERS:
        dest = chambers / reader / name
        require(not dest.is_symlink() and not dest.parent.is_symlink(), "Indirect chamber")
        if dest.exists():
            require({p.name for p in dest.iterdir()} == names, "Unexpected chamber attachments")
        for file in sorted(names):
            source = admin / stage / reader / file
            require(not (dest / file).is_symlink(), "Indirect attachment")
            blind.write(dest / file, source.read_bytes(), check)


def run(step, root, check=False):
    root = Path(root)
    items, hashes = _inputs(root / "outputs")
    base = root / "blind"
    admin, chambers = base / "administration", base / "chambers"
    readers = [base / "readers" / f"{s}.jsonl" for s in blind.READERS]
    keys = [base / "sealed" / f"{s}.jsonl" for s in blind.READERS]
    first = [chambers / s / "first.jsonl" for s in blind.READERS]
    second = [chambers / s / "second.jsonl" for s in blind.READERS]
    lock = base / "commitments.json"
    if step == "phase1" and not check:
        require(not lock.exists(), "Existing P6 commitments")
        manifest = dict(**p5m_packets.make(items, base), arms=sorted(ARMS), panel=PIN, outputs=hashes)
        blind.seal(lock, manifest)
    manifest = blind.load(lock)
    require(manifest["arms"] == sorted(ARMS) and manifest["panel"] == PIN
            and manifest["outputs"] == hashes and manifest["readers"] == blind.file_hashes(readers),
            "P6 commitment mismatch")
    expected = {blind.qhash(x["question"]): {k: p5m_packets._project(a)[0] for k, a in x["arms"].items()}
                for x in items}
    batches = blind.packets(readers, expected)
    for batch in batches:
        for doc in batch.values():
            require({blind.visible(a) for a in doc["answers"]} == set(expected[blind.qhash(doc["question"])].values()),
                    "Unrecognized packet content")
    prior = check or step != "phase1"
    blind.stage1(admin, batches, prior, commitments=manifest["sealed"], arms=ARMS)
    _deliver(admin, chambers, "phase1", prior)
    if step == "phase1":
        return
    if step == "phase2":
        blind.stage2(admin, batches, first, check, source=blind.targets)
        _deliver(admin, chambers, "phase2", check)
        return
    require(step == "score", "Unknown reader stage")
    _deliver(admin, chambers, "phase2", True)
    decoded = blind.decode(admin, batches, first, second, keys, ARMS, check, source=blind.targets)
    actual = {x["question_sha256"]: {k: a["visible"] for k, a in x["arms"].items()} for x in decoded}
    require(actual == expected, "Arm identity drift after decoding")
    blind.seal(admin / "metrics.json", evaluate(decoded), check)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("phase1", "phase2", "score"))
    parser.add_argument("--root", type=Path, default=Path("data/p6"))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    run(args.step, args.root, args.check)
    print(args.step, "validated for six questions and two readers")
