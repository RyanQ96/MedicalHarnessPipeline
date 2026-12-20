"""Pure post-generation P6.D observations. No mutation, retries or prose logging."""

from collections import Counter
import json

from scripts import p6_io as io, p6_plan as planning


def _size(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _rows(value, key):
    entries = value.get(key) if isinstance(value, dict) else None
    return [x if isinstance(x, dict) else {} for x in entries] if isinstance(entries, list) else []


def _counts():
    return dict(total=0, exact=0, valid=0, invalid_quote=0, invalid_provenance=0,
                unknown_source=0, unanchored=0, nonresult=0)


def _pointer(totals, pointer, sources, allowed, is_result):
    totals["total"] += 1
    ptr = pointer if isinstance(pointer, dict) else {}
    sid, quote = ptr.get("source"), ptr.get("quote")
    if not isinstance(sid, str) or sid not in sources:
        totals["unknown_source"] += 1
        totals["invalid_provenance"] += 1
        return
    source = sources[sid]
    exact = isinstance(quote, str) and bool(quote.strip()) and quote in source["text"]
    unanchored = allowed is None
    invalid = unanchored or sid not in allowed
    excluded = (is_result or ptr.get("role") in ("direction", "value", "uncertainty")) and (
        planning.source_kind(source) in ("design", "title"))
    totals["unanchored"] += unanchored
    totals["invalid_provenance"] += invalid
    totals["invalid_quote"] += not exact
    totals["nonresult"] += excluded
    totals["exact"] += exact
    totals["valid"] += exact and not invalid and not excluded


def _action(row):
    value = row.get("action")
    return value if value in planning.ACTIONS else "invalid"


def _plan(payload, value):
    rows, sources = _rows(value, "rows"), payload["sources"]
    findings = {f["id"]: f["source_ids"] for f in payload["findings"]}
    results, contexts, order = _counts(), _counts(), []
    for row in rows:
        fid = row.get("id")
        if fid not in payload["selected"]:
            fid = None
        pointer = row.get("result")
        parts = row.get("context")
        parts = parts if isinstance(parts, list) else []
        order.append(dict(id=fid, action=_action(row), result=pointer is not None, context=len(parts),
                          fields=[k if k in ("id", "action", "result", "context", "unknown", "conflict")
                                  else "extra" for k in row]))
        allowed = None
        if pointer is not None:
            original = findings.get(fid, [])
            _pointer(results, pointer, sources, original, True)
            sid = pointer.get("source") if isinstance(pointer, dict) else None
            if sid in original:
                allowed = {k for k, s in sources.items() if s["record_id"] == sources[sid]["record_id"]}
        for part in parts:
            _pointer(contexts, part, sources, allowed, False)
    try:
        normalized = planning.validate(payload, value)["rows"]
    except ValueError:
        normalized = None
    counts = Counter(r["action"] for r in normalized or [])
    valid = normalized is not None
    return dict(valid=valid, structure_valid=valid, n=len(rows), order=order,
                actions=dict(Counter(map(_action, rows))), validated_actions=dict(counts),
                informative=counts["keep"] + counts["correct"], omit=counts["omit"],
                unknown=counts["unknown"], conflict=counts["conflict"],
                result=results, context=contexts,
                invalid_quote=results["invalid_quote"] + contexts["invalid_quote"],
                invalid_provenance=results["invalid_provenance"] + contexts["invalid_provenance"])


def _write(payload, value):
    rows, sources = _rows(value, "sentences"), payload["sources"]
    texts, signatures, cited = [], [], set()
    repeated = missing = unknown = 0
    for row in rows:
        text = row.get("text")
        if isinstance(text, str) and text.strip():
            texts.append(text)
            signatures.append(_size([text, row.get("source_ids")]))
        ids = row.get("source_ids")
        if not isinstance(ids, list) or not ids:
            missing += 1
            continue
        seen = set()
        for sid in ids:
            if not isinstance(sid, str) or not sid.strip():
                missing += 1
                continue
            repeated += sid in seen
            seen.add(sid)
            if sid in sources:
                cited.add(sid)
            else:
                unknown += 1
    try:
        io.normalize(value.get("sentences") if isinstance(value, dict) else None, sources)
        io_valid = True
    except ValueError:
        io_valid = False
    valid = io_valid and set(value) == {"sentences"}
    return dict(valid=valid, structure_valid=valid, io_valid=io_valid, n=len(rows),
                nonempty=bool(texts), nonempty_sentences=len(texts), at_10=len(rows) == 10,
                over_10=len(rows) > 10, duplicate_sentences=len(texts) - len(set(texts)),
                duplicate_rows=len(signatures) - len(set(signatures)), repeated_ids=repeated,
                missing_ids=missing, unknown_ids=unknown, cited_unique=len(cited))


def inspect(kind, payload, value):
    """Summarize a decoded final object. A missing final has no measured serialized length.

    A plan passing structural validation may still contain inexact quotes. Inspect the
    separate pointer counts and validated actions. Exact quotes do not prove relevance.
    Duplicate counts are excess occurrences. Missing IDs count empty citation lists or
    malformed individual IDs. Only identifiers in the source inventory count as cited.
    """
    if kind not in ("plan", "write"):
        raise ValueError("Expected plan or write")
    details = (_plan if kind == "plan" else _write)(payload, value)
    encoded = _size(value) if value is not None else None
    status = "no_final" if value is None else "valid" if details["valid"] else "invalid"
    return dict(kind=kind, status=status, present=value is not None,
                serialized_chars=len(encoded) if encoded is not None else None,
                serialized_bytes=len(encoded.encode()) if encoded is not None else None, **details)
