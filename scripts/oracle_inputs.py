"""Offline SPARK Demo oracle only. Never pass the returned audit mapping to the harness."""
import csv
from pathlib import Path

from medharness import evaluate, focus
from scripts.demo_funnel import resolve


# Individual W4 hashes bind facts, locators and text, but omit scope and paper lists.
W4_MANIFEST = "2b4e001b62a25687bfa8969666a727a01e6677dcfd7ee285dcb31f906929e52b"


def _manifest(gold, rows):
    papers = sorted((g["qid"], g["question"], sorted(g["pmids"]), sorted(g.get("out_of_corpus_pmids", [])))
                    for g in gold)
    probes = sorted((r["qid"], r["id"], r["scope"], r["hash"]) for r in rows)
    return evaluate.digest([papers, probes])


def _position(sid):
    if "#a" in sid:
        return -1, int(sid.split("#a")[1])
    paragraph, sentence = sid.split(":")[1].split(".s")
    return int(paragraph), int(sentence)


def _question(g, rows, pubmed, pmc):
    qid = g["qid"]
    pmids = []
    for pmid in sorted(g["pmids"], key=int):
        available = bool(pubmed.get("pmid", pmid) or pmc.get("pmid", pmid))
        if available == (pmid in g.get("out_of_corpus_pmids", [])):
            raise ValueError(f"Snapshot changed for {pmid}")
        if available:
            pmids.append(pmid)

    selected, bundles = {}, {}
    for fact in g["nuggets"]:
        nid = fact["id"]
        row = rows[qid, nid]
        ids = row["spans"].split()
        if len(ids) != len(set(ids)) or bool(ids) != (row["scope"] != "unlocated"):
            raise ValueError(f"Invalid source list for {qid} / {nid}")
        sources = {sid: resolve(sid, pubmed, pmc) for sid in ids}
        if evaluate.digest([qid, fact, sources])[:16] != row["hash"]:
            raise ValueError(f"Stale source probe for {qid} / {nid}")
        if row["scope"] == "direct":
            selected.update(sources)
            bundles[nid] = ids

    # Never encode fact order, per-fact grouping or duplicate counts in the writer's E1, E2, ... lines.
    spans, canonical = [], {}
    for sid in sorted(selected, key=lambda s: (int(selected[s][0]), _position(s))):
        pmid, text = selected[sid]
        if (pmid, text) in canonical:
            continue
        canonical[pmid, text] = sid
        view, section = "abstract", "Abstract"
        if sid.startswith("PMC"):
            passage = pmc.get("pid", sid.split(".s")[0])
            view, section = "fulltext", passage.get("section", "")
        spans.append(dict(id=sid, key=pmid, view=view, section=section, text=text))
    audit = {nid: list(dict.fromkeys(canonical[selected[s]] for s in ids)) for nid, ids in bundles.items()}
    return dict(pmids=pmids, spans=spans), audit


def load_inputs(pubmed, pmc, gold=Path("eval/demo_gold_v2.jsonl"),
                probes=Path("docs/results/2026-12-16-w4-source-probes.csv")):
    """Return separate qid maps of source inputs and evaluator-only fact -> source ID bundles."""
    references = evaluate.read_jsonl(gold)
    with Path(probes).open(encoding="utf-8", newline="") as file:
        records = list(csv.DictReader(file))
    rows = {(r["qid"], r["id"]): r for r in records}
    expected = [(g["qid"], f["id"]) for g in references for f in g["nuggets"]]
    if (len(expected) != len(rows) or set(expected) != rows.keys()
            or _manifest(references, records) != W4_MANIFEST):
        raise ValueError("Changed W4 Demo questions, reference papers or source probes")
    inputs, audit = {}, {}
    for g in references:
        inputs[g["qid"]], audit[g["qid"]] = _question(g, rows, pubmed, pmc)
    return inputs, audit


def load_docs(h, source):
    """Load the same paper pool before either selection strategy, without moving probes to the front."""
    keys = set(source["pmids"]) | {sp["key"] for sp in source["spans"]}
    docs = {}
    for key in sorted(keys, key=int):
        hit = h.pubmed.get("pmid", key)
        if not hit or hit["pmid"] != key or "Retracted Publication" in hit.get("pub_types", []):
            raise ValueError(f"Unavailable or retracted oracle article {key}")
        docs[key] = h._doc(hit)
        focus._load_body(h, docs[key])
    originals = {sp["id"]: sp for doc in docs.values() for sp in h.spans_of(doc)}
    for sp in source["spans"]:
        if originals.get(sp["id"]) != sp:
            raise ValueError(f"Oracle span differs from indexed paper: {sp['id']}")
    return docs
