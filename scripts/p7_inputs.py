"""Build the P7 retired ledger and restrict each input to the prior single-report selection."""
from hashlib import sha256
import json
from pathlib import Path

from scripts import p5_blind as blind, p6_inputs, p6_writer
from scripts.p5_blind import require, qhash, signature
from scripts.p5m_plan import modules

PAPER = Path("docs/results/p7")
DATA = Path("data/p7")
P6_SHA = "eb1365d72a15b182c2cd3f3e105c5707c9ce0d6796142ba615e00094ef79a5fe"
RULE = "1c32d0e107ce9f5fcf993eaad36b71c49dbc40f4462cde6f9ae2d255266eab44"


def address(row, sid):
    span = row["spans"][sid]
    doc = row["docs"][span["key"]]
    if span["view"] == "fulltext":
        return bool(doc.get("pmcid")) and sid.startswith(doc["pmcid"] + ":")
    return sid.startswith(span["key"] + "#")


def restrict(row):
    selected = row["selected"]
    require(len(set(selected)) == len(selected) and set(selected) <= set(row["eligible"]),
            "Invalid historical selection")
    singles, removed = [], []
    for pos, key in enumerate(selected, 1):
        spans = row["candidates"][key]["spans"]
        require(spans and len(spans) == len(set(spans)), "Missing or duplicate historical link")
        reports = set()
        for sid in spans:
            span = row["spans"][sid]
            require(span["id"] == sid and address(row, sid), "Span address mismatch")
            reports.add(span["key"])
        if len(reports) == 1:
            singles.append(key)
        else:
            removed.append(pos)
    return singles, removed


def validate(payload, private):
    p6_writer.validate_binding(payload, private)
    require(set(payload) == {"question", "cards", "sources"} and payload["cards"], "Unexpected payload")
    require(set(private) == {"aliases", "row", "bindings"}, "Unexpected private data")
    aliases, row = private["aliases"], private["row"]
    require(set(row) == {"qid", "question", "docs", "spans"} and
            all(address(row, sid) for sid in row["spans"]), "Wrong coordinates")
    used = set()
    bindings = []
    for i, card in enumerate(payload["cards"], 1):
        ids = card["source_ids"]
        require(set(card) == {"id", "text", "source_ids"} and card["id"] == f"U{i}"
                and blind.string(card["text"]) and ids and len(set(ids)) == len(ids)
                and set(ids) <= aliases.keys(), "Invalid card")
        spans = [aliases[k] for k in ids]
        require(len({row["spans"][s]["key"] for s in spans}) == 1, "Mixed report")
        bindings.append(dict(text=card["text"], spans=spans))
        used.update(ids)
    require(used == set(aliases) and bindings == private["bindings"], "Unused or misassigned evidence")


def project(row, writer):
    ids, _ = restrict(row)
    require(ids, "No single-report selection")
    # Remove every unselected candidate before computing the source alias order.
    src = {k: row[k] for k in ("qid", "question", "candidates", "spans", "docs")}
    payload, private = p6_inputs._project(dict(src, selected=ids, eligible=ids), writer)
    index = {f["id"]: f for f in payload["findings"]}
    cards = [dict(index[k], id=f"U{i}") for i, k in enumerate(payload["selected"], 1)]
    private["bindings"] = [{k: row["candidates"][c][k] for k in ("text", "spans")} for c in ids]
    visible = dict(question=payload["question"], cards=cards, sources=payload["sources"])
    validate(visible, private)
    return visible, private


def material():
    require(blind.file_hashes([PAPER / "selection.md"]) == [RULE], "Selection rule drift")
    s = set(blind.panel("S"))
    path = Path("docs/results/p6/panel.json")
    require(blind.file_hashes([path]) == [P6_SHA], "P6 selection drift")
    p6 = {x["question_sha256"] for x in blind.load(path)["panel"]}
    require(len(s) == 9 and len(p6) == 6 and not s & p6, "Exclusion drift")
    hashes = blind.load(blind.PAPER / "panel.json")["inputs"]
    archive, rows, writer = {}, [], modules()[1]
    for cohort in ("p1", "p2", "p3"):
        raw = Path("data", cohort, "checkpoint", "paths.jsonl").read_bytes()
        require(sha256(raw).hexdigest() == hashes[cohort], "Checkpoint hash mismatch")
        pool = []
        for line in raw.splitlines():
            row = json.loads(line, object_pairs_hook=blind.unique)
            h = qhash(row["question"])
            require(h not in archive, "Repeated question")
            entry = archive[h] = dict(cohort=cohort, reason="P5.S" if h in s else "P6" if h in p6 else None)
            if entry["reason"]:
                continue
            ids, removed = restrict(row)
            entry.update(single=len(ids), removed_cross_positions=removed)
            if not ids:
                entry["reason"] = "empty_selection"
                continue
            entry.update(reason="outside_first_two", rank_key=qhash("P7.v1|" + row["question"]))
            pool.append((entry["rank_key"], h, row))
        require(len(pool) >= 2, "Incomplete stratum")
        for _, h, row in sorted(pool)[:2]:
            archive[h]["reason"] = "selected"
            rows.append(project(row, writer))
    require(len(archive) == 48 and s | p6 <= archive.keys(), "Unexpected retired inventory")
    panel = [dict(question_sha256=qhash(p["question"]), input_sha256=signature(p),
                  render_sha256=signature(v), units=len(p["cards"]), excerpts=len(p["sources"]),
                  reports=len(v["row"]["docs"])) for p, v in rows]
    return dict(rule=RULE, checkpoints=hashes, ledger=archive, panel=panel), rows


def panel():
    manifest, rows = material()
    require(manifest == blind.load(PAPER / "panel.json"), "Panel or input drift")
    return rows
