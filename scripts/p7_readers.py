"""P7 masked review and paired audits. No model, runner or network dependency."""
from collections import Counter
from pathlib import Path

from scripts import p5_blind as blind, p5m_packets, p5_metrics
from scripts import p6_io, p6_readers, p7_inputs, p7_writer, p7_metrics, p7_citations, p7_decision
from scripts.p5_blind import require, qhash

ARMS = ("R", "A", "B", "R_post", "A_post", "B_post")


def extract(payload, private, arms):
    """Rebuild ordered source and sentence views from each arm before blinding."""
    p7_inputs.validate(payload, private)
    require(set(arms) == set("RAB"), "Unexpected arms")
    out = {}
    for key, record in arms.items():
        raw, post, ids = record["raw"], record["post"], record["final_indices"]
        require(all(type(i) is int and 1 <= i <= len(raw) for i in ids)
                and ids == sorted(set(ids)) and [raw[i - 1] for i in ids] == post,
                "Final indices drift")
        if record["failure"]:
            require(key != "R" and not raw and not record["lineage"], "Hidden fallback")
        else:
            rows, trail = p7_writer.expand(payload, record["proposal"]["sentences"])
            for i, trace in enumerate(trail, 1):
                trace.update(raw_position=i, outcome=p7_writer._stage(i, record))
            require(rows == raw and trail == record["lineage"], "Evidence drift")
        for stage, label in (("raw", key), ("post", key + "_post")):
            rendered = p6_io._verifier().render(private["row"], record[stage], private["aliases"])
            require(record[stage + "_export"] == rendered, "Rendered answer drift")
            out[label] = dict(sentences=record[stage], sources=payload["sources"])
    require(arms["R"]["raw_export"]["sentence_support"] == private["bindings"], "Wrong control")
    return dict(question=payload["question"], arms={k: out[k] for k in ARMS})


def _details(answer, votes, sides, run, original, stage):
    rows = answer["sentences"]
    n = len(rows)
    positions = run["final_indices"] if stage == "post" else list(range(1, n + 1))
    seen = [r["text"] for r in original["raw"]]
    audits = p7_citations.attach(answer, votes["first"], sides)
    totals = Counter(sentences=n)
    for k, (item, row, pos) in enumerate(zip(audits, rows, positions, strict=True)):
        item.update(original_position=pos, copied_text=row["text"] in seen,
                    copied_with_links=row in original["raw"], outcome=run["lineage"][pos - 1]["outcome"])
        scope = "cross" if item["n_reports"] > 1 else "local"
        checks = [r["sentences"][k] for r in votes["first"]]
        item["dual_full"] = all(r["support"] == "full" for r in checks)
        for flag in ("overreach", "misbound"):
            item[flag] = any(r[flag] for r in checks)
        totals[scope] += 1
        for name in ("copied_text", "copied_with_links"):
            totals[name] += item[name]
        for name in ("n_links", "dual_full", "misbound", "overreach", "irrelevant_any", "irrelevant_both",
                     "uncertain_any", "missing_side_any", "relation_error_any"):
            totals[scope + "_" + name] += item[name]
        if stage == "raw" and item["outcome"] != "survived":
            totals[scope + "_lost"] += 1
    copy_fraction = totals["copied_text"] / n if n else None
    return dict(counts=dict(totals), sentences=audits, copied_fraction=copy_fraction,
                all_verbatim=bool(n and totals["copied_text"] == n),
                unchanged_prose=[r["text"] for r in rows] == seen)


def diagnostics(decoded, items, runs, sides):
    answers = {qhash(x["question"]): x["arms"] for x in items}
    seen = set()
    totals = {k: Counter() for k in ARMS}
    details = {}
    for result in decoded:
        q = result["question_sha256"]
        require(q in answers and q not in seen, "Question mismatch")
        seen.add(q)
        details[q] = {}
        for key, votes in result["arms"].items():
            stage = "post" if key.endswith("_post") else "raw"
            run = runs[q][key[0]]
            a = answers[q][key]
            require(p5m_packets._project(a)[0] == votes["visible"], "Crosswalk mismatch")
            d = _details(a, votes, sides, run, runs[q]["R"], stage)
            totals[key].update(d["counts"])
            details[q][key] = d
        diffs = {}
        for a, b in p7_metrics.PAIRS:
            left, right = runs[q][a[0]], runs[q][b[0]]
            diffs[a + "_vs_" + b] = dict(
                prose_changed=[s["text"] for s in left["post"]] != [s["text"] for s in right["post"]],
                sentence_links_changed=[s["source_ids"] for s in left["post"]] !=
                                       [s["source_ids"] for s in right["post"]],
                export_changed=blind.line(left["post_export"]["rendered"]) !=
                               blind.line(right["post_export"]["rendered"]))
        details[q]["paired"] = diffs
    require(seen == set(answers), "Incomplete audit")
    return dict(items=details, totals=totals)


def _records(root):
    folder = root / "outputs"
    paths = [folder / f"{n}.json" for n in range(1, 7)]
    require(set(folder.iterdir()) == set(paths) and all(p.is_file() and not p.is_symlink() for p in paths),
            "Expected six regular output files")
    items, runs = [], {}
    for (payload, private), path in zip(p7_inputs.panel(), paths, strict=True):
        data = blind.load(path)
        require(data["input"] == payload, "Payload mismatch")
        arms = data["result"]["arms"]
        items.append(extract(payload, private, arms))
        runs[qhash(payload["question"])] = data["result"]
    return items, runs, blind.file_hashes(paths)


def handoff(step, root=p7_inputs.DATA, check=False):
    """Seal both first readings and citation audits before opening any target."""
    root = Path(root)
    items, records, hashes = _records(root)
    runs = {q: record["arms"] for q, record in records.items()}
    base = root / "blind"
    admin, chambers = base / "administration", base / "chambers"
    readers = [base / "readers" / f"{s}.jsonl" for s in blind.READERS]
    keys = [base / "sealed" / f"{s}.jsonl" for s in blind.READERS]
    first, audits, second = [[chambers / s / f"{name}.jsonl" for s in blind.READERS]
                             for name in ("first", "citations", "second")]
    lock = base / "commitments.json"
    if step == "phase1" and not check:
        require(not lock.exists(), "Review already started")
        blind.seal(lock, dict(**p5m_packets.make(items, base), arms=sorted(ARMS), outputs=hashes))
    manifest = blind.load(lock)
    require(manifest["arms"] == sorted(ARMS) and manifest["outputs"] == hashes
            and manifest["readers"] == blind.file_hashes(readers), "Changed review commitment")
    expected = {qhash(x["question"]): {p5m_packets._project(a)[0] for a in x["arms"].values()} for x in items}
    batches = blind.packets(readers, expected)
    for batch in batches:
        for doc in batch.values():
            require({blind.visible(a) for a in doc["answers"]} == expected[qhash(doc["question"])],
                    "Changed answers")
    prior = check or step != "phase1"
    blind.stage1(admin, batches, prior, commitments=manifest["sealed"], arms=ARMS)
    p6_readers._deliver(admin, chambers, "phase1", prior)
    for side in blind.READERS:
        path = chambers / side / "citations.md"
        require(not path.is_symlink(), "Indirect rubric")
        blind.write(path, (p7_inputs.PAPER / "citations.md").read_bytes(), prior)
    if step == "phase1":
        return
    require(len({(p.stat().st_dev, p.stat().st_ino) for p in first + audits}) == 4,
            "First ballots must be independent")
    sides = [p7_citations.validate(batch, blind.read_rows(path))
             for batch, path in zip(batches, audits, strict=True)]
    for batch, path in zip(batches, first, strict=True):
        blind.ballot(batch, path)
    citation_lock = admin / "citations.lock"
    blind.seal(citation_lock, blind.file_hashes(audits), check or step == "score" or citation_lock.exists())
    if step == "phase2":
        blind.stage2(admin, batches, first, check, source=blind.targets)
        p6_readers._deliver(admin, chambers, "phase2", check)
        return
    require(step == "score", "Unknown phase")
    p6_readers._deliver(admin, chambers, "phase2", True)
    decoded = blind.decode(admin, batches, first, second, keys, ARMS, check, source=blind.targets)
    audit = diagnostics(decoded, items, runs, sides)
    paired = p7_metrics.contrasts(decoded, runs)
    stats = p5_metrics.evaluate(decoded)
    decision = p7_decision.assess(stats, audit, paired, records)
    for name, value in (("link_audit", audit), ("contrasts", paired), ("metrics", stats), ("decision", decision)):
        blind.seal(admin / (name + ".json"), value, check)
