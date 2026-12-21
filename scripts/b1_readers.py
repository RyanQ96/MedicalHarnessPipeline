"""Offline, two-reader whole-answer audit. See docs/b1_readers/README.md."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
import os
from pathlib import Path

from scripts import p5_blind as blind, p5_metrics as metrics, p5m_packets, p7_citations
from scripts.p5_blind import qhash, require


HERE = Path(__file__).resolve().parents[1]
DOCS = HERE / "docs/b1_readers"
# Orient each pair left vs right, with the proposal first.
ARMS = ("P", "B2", "B0", "O")


def regular(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink == 1,
            "Expected an independent regular file: " + path.name)
    return path


def verify(lock):
    manifest = regular(DOCS / "protocol.sha256").read_bytes()
    require(sha256(manifest).hexdigest() == lock, "Wrong protocol lock")
    for line in manifest.decode().splitlines():
        digest, name = line.split()
        require(sha256(regular(HERE / name).read_bytes()).hexdigest() == digest,
                "Changed protocol file: " + name)


def panel(raw):
    obj = json.loads(raw, object_pairs_hook=blind.unique)
    require(type(obj) is dict and set(obj) == {"items", "signed"} and type(obj["signed"]) is dict,
            "Expected only items and signed metadata")
    items = obj["items"]
    require(type(items) is list and len(items) == 6, "Exactly six items required")
    projected = p5m_packets._panel(items)  # validates even aliases, empty answers and local citations
    labels = set(items[0]["arms"])
    require(labels in (set(ARMS), {"O", "P"}), "Unexpected arms")
    for item in items:
        for view in item["arms"].values():
            for src in view["sources"].values():
                require(type(src) is dict and set(src) == {"record_id", "title", "year", "text"}
                        and type(src["title"]) is str and type(src["year"]) in (int, type(None))
                        and blind.string(src["record_id"]) and blind.string(src["text"]), "Source schema")
    return items, [a for a in ARMS if a in labels], {qhash(q): refs for q, _, refs in projected}


def reference(path, expected, admin, check):
    # Called by stage2/decode only AFTER both first-phase commitments. No default reference.
    raw = regular(path).read_bytes()
    rows = blind.index([json.loads(b, object_pairs_hook=blind.unique) for b in raw.splitlines()], "qid")
    selected = {}
    for row in rows.values():
        require(blind.string(row.get("question")), "Invalid target question")
        key = qhash(row["question"])
        if key in expected:
            require(key not in selected, "Ambiguous target question")
            targets = blind.index(row.get("nuggets"), "id")
            require(all(blind.string(t.get("text")) for t in targets.values()), "Invalid target text")
            selected[key] = [t["text"] for t in targets.values()]
    require(selected.keys() == expected.keys(), "Missing target question")
    blind.seal(admin / "targets.lock", sha256(raw).hexdigest(), check)
    return selected


def deliver(admin, chambers, phase, check):
    name = {"phase1": "first", "phase2": "second"}[phase]
    names = {"instructions.md"} | {f"item-{i:02}.txt" for i in range(1, 7)}
    for side in blind.READERS:
        dest = chambers / side / name
        if dest.exists():
            require({p.name for p in dest.iterdir()} == names, "Unexpected attachments")
        for file in sorted(names):  # never distribute admin JSONL, locks or keys
            blind.write(dest / file, (admin / phase / side / file).read_bytes(), check)


def score_arm(view, votes, sides, count):
    first, second = votes["first"], votes["second"]
    links = p7_citations.attach(view, first, sides)
    full = [{i for i, s in enumerate(v["sentences"], 1) if s["support"] == "full"} for v in first]
    supported = full[0] & full[1]
    flags = {f: [{i for i, s in enumerate(v["sentences"], 1) if s[f]} for v in first]
             for f in ("misbound", "overreach")}
    clean = supported.difference(*flags["misbound"], *flags["overreach"])
    stats = dict(questions=1, targets=count, empty=int(not links), sentences=len(links),
                 supported=len(supported), unsupported=len(links) - len(supported), split=0, unresolved=0,
                 support_disagreement=0, support_uncertain=0)
    for left, right in zip(*(v["sentences"] for v in first), strict=True):
        stats["support_disagreement"] += int(left["support"] != right["support"])
        stats["support_uncertain"] += int("uncertain" in (left["support"], right["support"]))
    for field, (a, b) in flags.items():
        stats.update({field + "_any": len(a | b), field + "_both": len(a & b)})
    for field in ("n_links", "n_reports", "irrelevant_any", "irrelevant_both", "uncertain_any",
                  "uncertain_both", "missing_side_any", "missing_side_both", "relation_error_any",
                  "relation_error_both"):
        stats[field] = sum(s[field] for s in links)
    hits = {k: [] for k in metrics.METRICS}
    require(len(second) == 2, "Two readers required")
    for i, a, b in zip(range(1, count + 1), *second, strict=True):
        key = f"t{i}"
        require(a["target_id"] == b["target_id"] == key, "Misaligned target")
        if a["groups"] is None or b["groups"] is None:
            stats["unresolved"] += 1
        elif bool(a["groups"]) != bool(b["groups"]):
            stats["split"] += 1
        ga, gb = (metrics._groups(v, supported) for v in (a, b))
        for name, yes in (("first", a["groups"]), ("second", b["groups"]),
                          ("credited", a["groups"] and b["groups"]), ("grounded", ga and gb),
                          ("shared", ga & gb), ("strict", all(metrics._groups(v, clean) for v in (a, b)))):
            if yes:
                hits[name].append(key)
    stats.update({k: len(v) for k, v in hits.items()})
    sentences = [dict(row, **audit) for row, audit in zip(view["sentences"], links, strict=True)]
    return dict(stats=stats, **hits, clean=sorted(clean), supported=sorted(supported),
                readers=first, target_votes=second, sentences=sentences)


def report(items, decoded, sides, counts, arms):
    views = {qhash(x["question"]): x["arms"] for x in items}
    details, totals, pairs = [], {a: Counter() for a in arms}, defaultdict(list)
    for item in decoded:
        q, raw = item["question_sha256"], item["arms"]
        scored = {a: score_arm(views[q][a], raw[a], sides, counts[q]) for a in arms}
        for a in arms:
            totals[a].update(scored[a]["stats"])
        comps = []
        for a, b in combinations(arms, 2):
            pair = metrics._pair(a, b, raw, scored)
            pairs[a, b].append(pair)
            comps.append(pair)
        details.append(dict(question_sha256=q, arms=scored, pairs=comps))
    summaries = [dict(left=a, right=b, questions=len(rows), targets=sum(counts.values()),
                      identical_visible=sum(r["duplicate"] for r in rows),
                      preference=metrics._tally((r["preference"] for r in rows), metrics.OUTCOMES),
                      drift={k: metrics._drift_summary([r["drift"][k] for r in rows]) for k in metrics.METRICS})
                 for (a, b), rows in pairs.items()]
    return dict(questions=len(details), targets=sum(counts.values()), arms=totals, pairs=summaries, items=details)


def validate_layout(root, admin, chambers, readers):
    """Reject links and stray attachments without traversing the private key store."""
    for folder in (root / "sealed", root / "readers", admin, chambers, admin / "phase1", admin / "phase2"):
        require(not folder.is_symlink(), "Indirect directory")
    if chambers.exists():
        require({p.name for p in chambers.iterdir()} <= set(blind.READERS), "Unexpected chamber")
    for path in readers:
        regular(path)
    if admin.exists():
        for path in admin.iterdir():
            if path.name not in ("phase1", "phase2"):
                regular(path)
    allowed = {"first", "first.jsonl", "citations.jsonl"}
    if (admin / "order.private.json").exists():
        allowed.update(("second", "second.jsonl"))
    for side in blind.READERS:
        dest = chambers / side
        require(not dest.is_symlink(), "Indirect chamber")
        if dest.exists():
            for path in dest.iterdir():
                require(path.name in allowed, "Unexpected chamber files")
                if path.suffix == ".jsonl":
                    regular(path)
        for folder in (dest / "first", dest / "second", admin / "phase1" / side, admin / "phase2" / side):
            require(not folder.is_symlink(), "Indirect packet")
            if folder.exists():
                for path in folder.iterdir():
                    regular(path)


def stage(step, root, data, lock, targets=None, check=False):
    require(blind.PAPER == DOCS, "Use the isolated CLI with the standalone rubric")
    require((targets is None) == (step == "phase1"), "Supply --targets only for phase2 and score")
    require(not root.is_symlink() and all(not p.is_symlink() for p in root.parents), "Indirect root")
    require(not data.resolve().is_relative_to(root.resolve()), "Use an external input file")
    raw = regular(data).read_bytes()
    items, arms, expected = panel(raw)
    admin, chambers = root / "administration", root / "chambers"
    readers, keys = [[root / d / f"{s}.jsonl" for s in blind.READERS] for d in ("readers", "sealed")]
    first, cites, second = [[chambers / s / f"{name}.jsonl" for s in blind.READERS]
                            for name in ("first", "citations", "second")]
    commitment = root / "commitments.json"
    prior = check or step != "phase1"
    if not prior:
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        blind.seal(commitment, dict(**p5m_packets.make(items, root), input=sha256(raw).hexdigest(),
                                    protocol=lock, arms=arms))
    manifest = blind.load(regular(commitment))
    validate_layout(root, admin, chambers, readers)
    if step == "phase2" and not check:
        require(not (admin / "phase2").exists(), "Targets already released; use --check")
    if step == "score" and not check:
        require(not (admin / "metrics.json").exists(), "Already scored; use --check")
    require(manifest["protocol"] == lock and manifest["arms"] == arms and
            manifest["input"] == sha256(raw).hexdigest() and manifest["readers"] == blind.file_hashes(readers),
            "Changed input, protocol or readers")
    batches = blind.packets(readers, expected)
    for batch in batches:
        for doc in batch.values():
            require({blind.visible(a) for a in doc["answers"]} == set(expected[qhash(doc["question"])].values()),
                    "Wrong reader content")
    blind.stage1(admin, batches, prior, commitments=manifest["sealed"], arms=arms)
    deliver(admin, chambers, "phase1", prior)
    if step == "phase1":
        return
    scoring = step == "score"
    for path in first + cites + (second if scoring else []):
        regular(path)
    sides = [p7_citations.validate(batch, blind.read_rows(path))
             for batch, path in zip(batches, cites, strict=True)]
    for batch, path in zip(batches, first, strict=True):
        blind.ballot(batch, path)
    citation_lock = admin / "citations.lock"
    blind.seal(citation_lock, blind.file_hashes(cites), check or scoring or citation_lock.exists())
    counts = {}

    def source():
        require(not targets.resolve().is_relative_to(root.resolve()), "Use an external reference file")
        ref = reference(targets, expected, admin, check or scoring or (admin / "targets.lock").exists())
        counts.update({k: len(v) for k, v in ref.items()})
        return ref

    if not scoring:
        blind.stage2(admin, batches, first, check, source=source)
        deliver(admin, chambers, "phase2", check)
        return
    deliver(admin, chambers, "phase2", True)
    for key in keys:  # no content access; blind.decode first validates and seals second ballots
        if key.is_symlink() or key.exists():
            regular(key)
    decoded = blind.decode(admin, batches, first, second, keys, arms, check, source=source)
    require({d["question_sha256"]: {a: v["visible"] for a, v in d["arms"].items()}
             for d in decoded} == expected, "Arm crosswalk mismatch")
    blind.seal(admin / "metrics.json", report(items, decoded, sides, counts, arms), check)


def main():
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("step", choices=("phase1", "phase2", "score"))
    for flag in ("input", "root", "targets"):
        parser.add_argument("--" + flag, type=Path, required=flag != "targets")
    parser.add_argument("--lock", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    verify(args.lock)
    blind.PAPER = DOCS  # CLI process only: use standalone instructions, never the default panel or targets
    stage(args.step, args.root, args.input, args.lock, args.targets, args.check)
    print("Verified", args.step, sha256((args.root / "commitments.json").read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
