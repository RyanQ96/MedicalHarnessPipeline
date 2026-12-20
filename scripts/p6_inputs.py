"""Deterministic retired P6 panel. Only the first member of each pair is public."""
from hashlib import sha256
import json
from pathlib import Path

from scripts.p5_blind import PAPER, panel, qhash, require, unique
from scripts.p5m_plan import modules, rendering_data


def _choose(raw, digest, excluded):
    require(sha256(raw).hexdigest() == digest, "Retired checkpoint drift")
    pool = []
    for encoded in raw.splitlines():
        row = json.loads(encoded, object_pairs_hook=unique)
        if qhash(row["question"]) in excluded:
            continue
        eligible, selected = row["eligible"], row["selected"]
        require(set(selected) <= set(eligible), "Selected outside eligible")
        if eligible and selected:
            pool.append(row)
    require(len(pool) >= 2, "Insufficient retired inputs")
    return sorted(pool, key=lambda r: qhash("P6.v1|" + r["question"]))[:2]


def _project(row, writer):
    eligible = row["eligible"]
    require(len(set(eligible)) == len(eligible), "Duplicate eligible ID")
    # Limit fields before the pinned content sort, including inside each candidate.
    candidates = {i: {k: row["candidates"][i][k] for k in ("text", "spans")} for i in eligible}
    spans = {s: {k: row["spans"][s][k] for k in ("id", "key", "section", "view", "text")}
             for c in candidates.values() for s in c["spans"]}
    fields = ("authors", "doi", "journal", "key", "pmcid", "pmid", "title", "year")
    docs = {key: {k: row["docs"][key][k] for k in fields if k in row["docs"][key]}
            for key in {s["key"] for s in spans.values()}}
    clean = dict(question=row["question"], eligible=eligible, candidates=candidates, spans=spans, docs=docs)
    flat, aliases = writer.project(clean)
    order = sorted(eligible, key=lambda i: writer.digest(writer.encode(candidates[i])))
    labels = {i: f"F{j}" for j, i in enumerate(order, 1)}
    findings = []
    for i, f in zip(order, flat["findings"], strict=True):
        require(f["text"] == candidates[i]["text"] and
                [aliases[s] for s in f["source_ids"]] == candidates[i]["spans"], "Projection drift")
        findings.append(dict(id=labels[i], text=f["text"], source_ids=f["source_ids"]))
    payload = dict(question=flat["question"], findings=findings, sources=flat["sources"],
                   selected=[labels[i] for i in row["selected"]])
    private = dict(row=rendering_data(dict(clean, qid=row["qid"]), aliases), aliases=aliases)
    return payload, private


def examples():
    excluded = set(panel("S"))
    require(len(excluded) == 9, "Wrong exclusion count")
    raw = (PAPER / "panel.json").read_bytes()
    require(sha256(raw).hexdigest() == "202452d4f294b04a2fe6ace88d038ce41afa54fb02775c2d6550d5a6803376c9",
            "Public selection drift")
    hashes = json.loads(raw)["inputs"]
    rows = []
    for name in ("p1", "p2", "p3"):
        path = Path("data", name, "checkpoint", "paths.jsonl")
        rows.extend(_choose(path.read_bytes(), hashes[name], excluded))
    require(len({r["question"] for r in rows}) == 6, "Duplicate P6 question")
    _, writer, _ = modules()
    yield from (_project(r, writer) for r in rows)
