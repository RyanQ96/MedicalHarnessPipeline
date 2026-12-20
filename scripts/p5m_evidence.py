"""Privileged preparation of the P5.M evidence-only diagnostic.

Use the exact archived documents and the pinned retired references. Only the
first return value of build_input may go to a writer. Keep references, source
coordinates and the private alias table outside generation. Selection uses
privileged locations and cannot measure deployed retrieval or prove sufficiency.
"""
from hashlib import sha256
import json
import re

from medharness.corpus import sentences


# Same pins as p1_blind, p2_blind and p3_blind. This module needs no scorer,
# model client or index, including on a CPU-only preparation host.
_PANELS = {
    "W16": (12, "e50ff07fa45ecdf67df8d47a326baf6731b123a6f69e4e3f89cde141ff4084c4"),
    "W14": (18, "073659d1e6a315d2c361d31f0ea799e2bb7b8231610952212cb44d7053f0d745"),
    "W12": (18, "bf7699acb850d6540a2e4fd5104720da1ebce57b068ddbd18daf3d7c2d139b0d"),
}


def _require(valid, reason):
    if not valid:
        raise ValueError(reason)


def _panel(qid):
    match = isinstance(qid, str) and re.fullmatch(r"(W[0-9]+)_EXT_([0-9]{2})", qid)
    _require(match and match[1] in _PANELS, "Unknown development panel")
    size, digest = _PANELS[match[1]]
    _require(1 <= int(match[2]) <= size, "Unknown question position")
    return size, digest


def load_reference(qid, raw_bytes):
    """Verify one complete locked gold.jsonl byte stream before selecting a row."""
    size, digest = _panel(qid)
    _require(isinstance(raw_bytes, bytes) and sha256(raw_bytes).hexdigest() == digest,
             "Reference digest mismatch")
    rows = [json.loads(line) for line in raw_bytes.splitlines()]
    matches = [r for r in rows if r.get("qid") == qid]
    _require(len(rows) == size and len(matches) == 1, "Reference membership mismatch")
    return matches[0]


def _sources(reference, docs):
    sources = reference.get("sources")
    _require(isinstance(sources, list) and sources, "Missing source manifest")
    originals = {}
    for src in sources:
        pmid = src.get("source_pmid")
        _require(isinstance(pmid, str) and re.fullmatch("[1-9][0-9]*", pmid)
                 and pmid not in originals, "Invalid source identity")
        doc = docs.get(pmid)
        _require(doc and doc.get("pmid") == pmid and doc.get("key", pmid) == pmid,
                 "Missing or mismatched archived article")
        abstract = doc.get("abstract")
        _require(isinstance(abstract, str) and abstract.strip()
                 and sha256(abstract.encode()).hexdigest() == src.get("abstract_sha256"),
                 "Archived abstract differs from locked source")
        for field in ("title", "year"):
            if "source_" + field in src:
                _require(src["source_" + field] == doc.get(field), "Article metadata mismatch")
        # Harness.spans_of and w9_seal.check_quote use this same split.
        originals[pmid] = sentences(abstract)
    return originals


def build_input(question, reference, docs, *, context_ids=(), archived_spans=None, include_metadata=False):
    """Return (writer payload, private E# -> original span ID mapping).

    Pass a row from load_reference, the archived question and trace['docs'].
    context_ids is a flat, independently reviewed list of abstract coordinates
    from those articles. No scope, study identifier or neighboring lines are
    added automatically. When available, previously materialized trace spans
    provide an additional integrity check. Missing spans can be reconstructed
    from an authenticated complete abstract. An absent article is fatal.
    """
    _panel(reference.get("qid"))
    _require(isinstance(question, str) and question.strip() and reference.get("question") == question,
             "Question mismatch")
    originals = _sources(reference, docs)
    wanted = set()
    nuggets = reference.get("nuggets")
    _require(isinstance(nuggets, list) and nuggets, "Missing source locations")
    for nugget in nuggets:
        pmid, ids = nugget.get("source_pmid"), nugget.get("source_span_ids")
        _require(pmid in originals and isinstance(ids, list) and ids
                 and all(isinstance(i, str) for i in ids), "Missing result coordinates")
        first = re.fullmatch(r"[0-9]+#a([0-9]+)", ids[0])
        _require(first and len(first[1]) <= len(str(len(originals[pmid]))), "Invalid abstract coordinate")
        start = int(first[1])
        stop = start + len(ids)
        _require(stop <= len(originals[pmid]) and ids == [f"{pmid}#a{i}" for i in range(start, stop)],
                 "Result coordinate mismatch")
        quote = nugget.get("source_span")
        _require(isinstance(quote, str) and quote in docs[pmid]["abstract"]
                 and sentences(quote) == originals[pmid][start:stop], "Archived quote mismatch")
        wanted.update(ids)

    _require(isinstance(context_ids, (tuple, list)) and all(isinstance(i, str) for i in context_ids),
             "Expected flat approved context coordinates")
    wanted.update(context_ids)
    payload = {"question": question, "lines": []}
    links = {}
    reports = {}
    for number, pmid in enumerate(sorted(originals, key=int), 1):
        doc = docs[pmid]
        alias = f"R{number}"
        if include_metadata:
            title, year = doc.get("title"), doc.get("year")
            _require((title is None or isinstance(title, str)) and (year is None or type(year) is int),
                     "Malformed report metadata")
            reports[alias] = dict(pmid=pmid, title=title, year=year)
        for pos, text in enumerate(originals[pmid]):
            sid = f"{pmid}#a{pos}"
            if sid not in wanted:
                continue
            if archived_spans is not None and sid in archived_spans:
                span = archived_spans[sid]
                _require(span.get("id") == sid and span.get("key") == pmid
                         and span.get("view") == "abstract" and span.get("text") == text,
                         "Archived span mismatch")
            label = f"E{len(links) + 1}"
            links[label] = sid
            payload["lines"].append(dict(id=label, report=alias, text=text))
    _require(wanted == set(links.values()), "Context outside the approved article abstracts")
    if include_metadata:
        payload["reports"] = reports
    return payload, links
