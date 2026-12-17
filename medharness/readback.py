"""Claim-directed lookup within each cited paper. Scores rank text, never establish support."""
import re

from .pipeline import stems


def _passages(h, doc, pmid, pmcid, limit):
    """Use only the challenge index, even when the state already caches passages."""
    if not getattr(h, "pmc", None):
        return {}, "index_unavailable"
    if not (pmcid or pmid):
        return {}, "missing_identifier"
    if limit <= 0:
        return {}, "lookup_disabled"

    field, target = ("pmcid", pmcid) if pmcid else ("pmid", pmid)
    try:
        hits = h.pmc._hits(h.pmc.term(field, target), limit + 1)
    except (OSError, RuntimeError, ValueError):
        return {}, "index_error"
    if not hits:
        return {}, "not_indexed"

    # Some PubMed records have no PMC link. Never pool multiple PMC records for a PMID.
    if not pmcid:
        ids = {p.get("pmcid") for p in hits if p.get("pmid") == pmid}
        if len(ids) != 1 or not all(ids):
            return {}, "ambiguous_identifier"
        pmcid, = ids
    if not pmid and len({p["pmid"] for p in hits if p.get("pmid") and p.get("pmcid") == pmcid}) > 1:
        return {}, "ambiguous_identifier"

    rows = {}
    reason = "passage_limit" if len(hits) > limit else ""
    for p in hits[:limit]:
        pid = p.get("pid", "")
        if (p.get(field) != target or p.get("pmcid") != pmcid
                or (pmid and p.get("pmid") and p["pmid"] != pmid)
                or not re.fullmatch(r"PMC\d+:\d+", pid) or pid.split(":")[0] != pmcid
                or p.get("kind") == "title" or not p.get("text")):
            continue
        old = doc.get("passages", {}).get(pid)
        if old and (old.get("text") != p["text"] or old.get("section") != p.get("section", "")):
            reason = reason or "passage_conflict"
            continue
        # corpus._table flattens rows plus footnotes and caps the combined field.
        if p.get("kind") == "table" and len(p["text"]) >= 4000:
            reason = reason or "table_at_char_limit"
        rows[pid] = dict(kind=p.get("kind"), section=p.get("section", ""), text=p["text"])
    if not rows:
        return {}, reason or "identifier_mismatch"
    return {pid: rows[pid] for pid in sorted(rows, key=lambda x: int(x.split(":")[1]))}, reason


def _rank(lines, cited, claim, cfg):
    """Favor missing claim terms and nearby qualifiers. Preserve whole spans in source order."""
    words = set(stems(claim))
    missing = words.difference(t for sp in cited for t in stems(sp["text"]))
    used = {sp["text"] for sp in cited}
    ids = {sp["id"] for sp in cited}
    scores = [0] * len(lines)
    radius = max(0, cfg.get("neighbors", 1))
    groups = [sp["id"].split(".s")[0] if sp["view"] == "fulltext" else "abstract" for sp in lines]
    for i, sp in enumerate(lines):
        overlap = words.intersection(stems(sp["text"]))
        direct = len(overlap) + 2 * len(overlap & missing)
        # A population or footnote adjacent to a result may share no query terms.
        context = max(direct, int(sp["id"] in ids))
        for j in range(max(0, i - radius), min(len(lines), i + radius + 1)):
            if groups[i] == groups[j]:
                scores[j] = max(scores[j], context / (1 + abs(i - j)))

    remaining = cfg.get("max_chars", 5000)
    chosen, candidates = [], 0
    for i in sorted(range(len(lines)), key=lambda i: -scores[i]):
        sp = lines[i]
        if not scores[i] or sp["id"] in ids or sp["text"] in used:
            continue
        used.add(sp["text"])
        candidates += 1
        if len(chosen) < cfg.get("max_spans", 8) and len(sp["text"]) <= remaining:
            chosen.append(i)
            remaining -= len(sp["text"])
    return [lines[i] for i in sorted(chosen)], candidates


def _article(h, s, key, cited, claim, cfg):
    doc = s.docs.get(key)
    result = dict(key=key, scope="unavailable", spans=[], passages=0, body_passages=0,
                  candidates=0, snippet_truncated=False)
    if not doc:
        return dict(result, reason="missing_document")
    pmcids = {sp["id"].split(":")[0] for sp in cited if sp.get("view") == "fulltext"}
    if doc.get("pmcid"):
        pmcids.add(doc["pmcid"])
    if re.fullmatch(r"PMC\d+", key):
        pmcids.add(key)
    # A PMC-only stub may still be keyed by PMID even without a PubMed record.
    pmid = doc.get("pmid") or (key if key.isdigit() else None)
    wrong_key = any("#" in sp["id"] and sp["id"].split("#")[0] != key for sp in cited)
    if wrong_key or doc.get("key", key) != key or len(pmcids) > 1 or (key.isdigit() and pmid != key):
        return dict(result, reason="identifier_mismatch")

    rows, reason = _passages(h, doc, pmid, next(iter(pmcids), None), cfg.get("max_passages", 512))
    body = sum(p["kind"] != "abstract" for p in rows.values())
    if (rows and reason == "passage_limit") or (body and reason):
        scope = "body_truncated"
    elif body:
        scope = "body_searched"
    elif doc.get("abstract") or rows:
        scope = "abstract_only"
    else:
        scope = "unavailable"
    # Regenerate canonical IDs and text from authenticated sources, never the cached body.
    lines = h.spans_of(dict(key=key, abstract=doc.get("abstract"), passages=rows))
    lines = [sp for sp in lines if sp["id"] not in s.spans
             or (s.spans[sp["id"]]["key"] == key and s.spans[sp["id"]]["text"] == sp["text"])]
    selected, count = _rank(lines, cited, claim, cfg)
    for sp in selected:
        if sp["view"] == "fulltext":
            pid = sp["id"].split(".s")[0]
            doc.setdefault("passages", {}).setdefault(pid, rows[pid])
    return dict(result, scope=scope, reason=reason or ("" if body else "no_indexed_body"),
                spans=selected, passages=len(rows), body_passages=body, candidates=count,
                snippet_truncated=count > len(selected))


def search(h, s, sentence, cfg):
    """Return candidate spans and lookup coverage per cited paper, in first-citation order.

    Only cache selected index passages for verbatim export. The caller decides whether
    to add any span to the evidence, citations or answer. Scope describes indexed text
    searched, while snippet_truncated describes the additional per-paper display limits.
    """
    groups = {}
    for sid in sentence["spans"]:
        if sid in s.spans:
            sp = s.spans[sid]
            groups.setdefault(sp["key"], []).append(sp)
    return dict(articles=[_article(h, s, k, cited, sentence["text"], cfg) for k, cited in groups.items()])
