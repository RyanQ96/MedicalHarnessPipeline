"""Offline three-way handoff from a sealed, shared CLI run. Never issues model calls."""
from argparse import ArgumentParser
import json
import os
from types import SimpleNamespace

from medharness import export
from scripts import full_writer_inputs as baseline
from scripts import p5_blind as blind, p5m_packets, p5_metrics, p6_readers, p7_citations
from scripts.p5_blind import require, signature, qhash, load

OTHER = baseline.HERE.parent / "wt-writer-delivery-97478af1"
DELIVERY = OTHER / "data/writer_delivery"
SOURCE = baseline.DATA
BASE = SOURCE / "paired_review"
ARMS = ("original", "B0", "B1")
EXECUTION = "82a289968842b5561d85ae0b3e946691012d875dbee261adb25bd13c13e00311"


def checked(root, name, digest):
    path = root / name
    require(path.resolve().is_relative_to(root.resolve()) and not path.is_symlink() and
            path.is_file() and baseline.digest(path) == digest, "Changed file " + name)
    return path


def answer(trace, bindings, rendered, cfg):
    """Preserve exact local attribution. Separately reproduce the article-level union."""
    state = SimpleNamespace(qid=trace["qid"], question=trace["question"], docs=trace["docs"],
                            spans=trace["spans"], answer=bindings)
    require(export.render(state, cfg["team_id"], cfg["submission_id"],
                          cfg["export"]["citation_field"]) == rendered, "Rendered object mismatch")
    require(not export.verbatim_issues(state), "Excerpt mismatch")
    rows, sources = [], {}
    for row in bindings:
        ids = row["spans"]
        require(ids and len(ids) == len(set(ids)), "Unbound or repeated excerpt")
        for sid in ids:
            span = state.spans[sid]
            require(span["id"] == sid, "Invalid span identity")
            doc = state.docs[span["key"]]
            sources[sid] = dict(record_id=export.record_id(doc), title=doc.get("title"),
                                year=doc.get("year"), text=span["text"])
        rows.append(dict(text=row["text"], source_ids=ids))
    view = dict(sentences=rows, sources=sources)
    p5m_packets._project(view)
    return view


def extract(trace, frozen, out, cfg):
    """Only the delivered answers enter preference and coverage. Audit failures separately."""
    require(out["original"] == frozen and out["bindings"] == trace["answer"] and
            set(out["candidates"]) == set(ARMS[1:]), "Incomplete delivery or changed comparator")
    views = {"original": answer(trace, trace["answer"], frozen, cfg)}
    records = {"original": dict(fallback=False, export_sha256=signature(frozen))}
    for name in ARMS[1:]:
        obj = out["candidates"][name]
        event = obj["outcome"]
        raw, kept = event["candidate"], event["admitted"]
        fallback = event["fallback"]
        require(type(fallback) is bool and
                len(obj["events"]) == event["attempts"] <= 3, "Invalid attempt accounting")
        if fallback:
            require(obj["bindings"] == trace["answer"] and obj["delivered"] == frozen and
                    event["reason"] != "delivered", "Changed fallback")
        else:
            require(kept and obj["bindings"] == kept and event["reason"] == "delivered",
                    "Non-admitted delivery")
        if kept:
            ids = event["final_indices"]
            require(ids == sorted(set(ids)) and all(type(j) is int and 1 <= j <= len(raw) for j in ids)
                    and kept == [raw[j - 1] for j in ids], "Invalid admission mapping")
        views[name] = answer(trace, obj["bindings"], obj["delivered"], cfg)
        records[name] = dict(fallback=fallback, reason=event["reason"], attempts=event["attempts"],
                             raw_count=len(raw), admitted_count=len(kept), raw_sha256=signature(raw),
                             admitted_sha256=signature(kept), surviving=event.get("final_indices", []),
                             export_sha256=signature(obj["delivered"]))
    return dict(question=trace["question"], arms=views), records


def records(up, plan, results):
    """Read only sealed outputs. Never open HTTP response files or model messages."""
    checked(OTHER, "docs/results/writer_delivery/execution.sha256", EXECUTION)
    orig = load(checked(SOURCE, "original.lock", up))
    spec = load(checked(DELIVERY, "plan.json", plan))
    done = load(checked(DELIVERY, "results.lock", results))
    require(spec["original"] == up and spec["code"] == EXECUTION and
            done["files"]["plan.json"] == plan and len(done["calls"]) <= 36 and
            done["reserved"] <= 98304 and "failure.json" not in orig, "Unmatched locked batch")
    for root, ledger in ((SOURCE / "original", orig), (DELIVERY, done["files"])):
        for file, digest in ledger.items():
            checked(root, file, digest)
    def base_file(name):
        return checked(SOURCE / "original", "run/" + name, orig["run/" + name])
    def lines(name):
        return [json.loads(row, object_pairs_hook=blind.unique)
                for row in base_file(name).read_bytes().splitlines()]
    manifest, originals = load(base_file("manifest.json")), lines("answers.jsonl")
    failed = [row["qid"] for row in lines("errors.jsonl")]
    panel = baseline.questions()
    require([signature(o) for o in originals] == spec["answers"] and
            manifest["git"]["commit"] == baseline.BASELINE and manifest["plans_from"] is None and
            signature(manifest["config"]) == load(baseline.PAPER / "assets.json")["runtime"] and
            manifest["n"] == len(panel) == 6 and len(set(failed)) == len(failed) == manifest["errors"]
            and set(failed) <= {q["info_need_id"] for q in panel}, "Wrong shared baseline")
    items, audit = [], {}
    for i, (q, obj) in enumerate(zip(panel, originals, strict=True), 1):
        qid, question = q["info_need_id"], q["info_need"]
        if qid in failed:
            trace = dict(qid=qid, question=question, docs={}, spans={}, answer=[])
        else:
            trace = load(base_file("traces/" + qid + ".json"))
            require(trace["qid"] == qid and trace["question"] == question, "Mismatched trace")
        file = f"outputs/{i}.json"
        result = load(checked(DELIVERY, file, done["files"][file]))
        view, report = extract(trace, obj, result, manifest["config"])
        items.append(view)
        audit[qhash(question)] = report
    return items, audit


def combine(items, audit, decoded, sides):
    from scripts.paired_delivery_metrics import assess
    stats = p5_metrics.evaluate(decoded)
    panel = {qhash(i["question"]): i["arms"] for i in items}
    details = {}
    for result in decoded:
        key = result["question_sha256"]
        details[key] = {}
        for label, votes in result["arms"].items():
            view = panel[key][label]
            require(p5m_packets._project(view)[0] == votes["visible"], "Arm crosswalk mismatch")
            links = p7_citations.attach(view, votes["first"], sides)
            for evidence, sentence in zip(links, view["sentences"], strict=True):
                evidence["text"] = sentence["text"]
            details[key][label] = dict(**audit[key][label], sentences=links)
    return dict(metrics=stats, audit=details, decision=assess(stats, details))


def stage(step, items, audit, signed, base=BASE, *, check=False, source=blind.targets):
    """Process a single phase. Only the final phase accesses the crosswalk."""
    require(step in ("phase1", "phase2", "score"), "Unknown phase")
    require(len(items) == 6 and all(set(row["arms"]) == set(ARMS) for row in items), "Six complete triplets")
    expected = {qhash(x["question"]): {p5m_packets._project(a)[0] for a in x["arms"].values()}
                for x in items}
    require(len(expected) == 6, "Duplicate question")
    admin, chambers = base / "administration", base / "chambers"
    readers, keys = [[base / folder / f"{s}.jsonl" for s in blind.READERS]
                     for folder in ("readers", "sealed")]
    first, citations, second = [[chambers / s / f"{name}.jsonl" for s in blind.READERS]
                                for name in ("first", "citations", "second")]
    lock = base / "commitments.json"
    if step == "phase1" and not check:
        require(not base.exists(), "No repeat masking")
        blind.seal(lock, dict(**p5m_packets.make(items, base), arms=list(ARMS), signed=signed))
    manifest = load(lock)
    require(manifest["signed"] == signed and manifest["arms"] == list(ARMS) and
            manifest["readers"] == blind.file_hashes(readers), "Changed batch")
    batches = blind.packets(readers, expected)
    for batch in batches:
        for item in batch.values():
            require({blind.visible(a) for a in item["answers"]} == expected[qhash(item["question"])],
                    "Changed reading")
    prior = check or step != "phase1"
    blind.stage1(admin, batches, prior, commitments=manifest["sealed"], arms=ARMS)
    p6_readers._deliver(admin, chambers, "phase1", prior)
    for side in blind.READERS:
        path = chambers / side / "citations.md"
        require(not path.is_symlink(), "Indirect citation rubric")
        blind.write(path, (baseline.HERE / "docs/results/p7/citations.md").read_bytes(), prior)
    if step == "phase1":
        return
    paths = first + citations + (second if step == "score" else [])
    require(all(p.is_file() and not p.is_symlink() for p in paths) and
            len({(p.stat().st_dev, p.stat().st_ino) for p in paths}) == len(paths), "Independent ballots")
    sides = [p7_citations.validate(batch, blind.read_rows(path))
             for batch, path in zip(batches, citations, strict=True)]
    for batch, path in zip(batches, first, strict=True):
        blind.ballot(batch, path)
    blind.seal(admin / "citations.lock", blind.file_hashes(citations), check or step == "score")
    if step == "phase2":
        blind.stage2(admin, batches, first, check, source=source)
        p6_readers._deliver(admin, chambers, "phase2", check)
        return
    p6_readers._deliver(admin, chambers, "phase2", True)
    decoded = blind.decode(admin, batches, first, second, keys, ARMS, check, source=source)
    for key, report in combine(items, audit, decoded, sides).items():
        blind.seal(admin / (key + ".json"), report, check)


def main():
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("phase1", "phase2", "score"))
    for name in ("up", "plan", "results", "review"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    code = checked(baseline.HERE, "docs/results/full_writer/review.sha256", args.review)
    for row in code.read_text().splitlines():
        expected, file = row.split()
        checked(baseline.HERE, file, expected)
    items, audit = records(args.up, args.plan, args.results)
    signed = dict(up=args.up, plan=args.plan, results=args.results, review=args.review)
    stage(args.step, items, audit, signed, check=args.check)
    print("Verified", args.step, baseline.digest(BASE / "commitments.json"))


if __name__ == "__main__":
    main()
