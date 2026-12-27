"""S54. One quote-anchored W2 offer and candidate assembly, with no admission or I/O."""

from hashlib import sha256
import re
import unicodedata

from medharness import _writer_contract as wc, comparison_completion as cc

from . import revision_delta as delta

__all__ = ["prepare", "apply"]

_MAX_EDITS = 3
_MAX_QUOTE = 64
_MAX_REPLACEMENT = 96
_NATIVE_OUTPUT = ("Return only the requested JSON, one complete English sentence ending in a period "
                  "for every original position, in order.")
_PATCH_OUTPUT = f"""Identify the smallest edits needed for a scientifically accurate standalone comparison.
Correct or narrow unsupported qualifiers. Distinguish recruitment from the sample actually analyzed,
original findings from follow-up, and each arm from its comparator. Check the time, type of result
and units. Retain real conditions and uncertainty. Do not attach unrelated measurements, sample
sizes or unrequested background. Add numerical detail only when necessary for correction or
completion and directly supported by this position's excerpts. Never guess a missing number.
Retain all numeric groups already in the draft.

Return only JSON with every sentenceN key in original order. Use [] for a complete draft.
Otherwise give up to {_MAX_EDITS} short edits, each with only "quote" and "replacement" strings.
Copy each quote exactly, including spaces, from the ORIGINAL draft for that position. It must be
nonblank, unique and at most {_MAX_QUOTE} characters. Edits are simultaneous, never sequential.
Use disjoint quotes. Anchor additions to existing words. Give the full substitute for just the
quoted span (at most {_MAX_REPLACEMENT} characters), or "" to delete an unsupported modifier.
Never cover the whole sentence, even across edits. Leave some original wording untouched.
The result must be one complete English sentence ending in a period. No IDs, rationale or scientific
labels. If no safe edit fits, return [] for that position."""


def _field():
    pair = wc.obj(quote=dict(type="string", minLength=1, maxLength=_MAX_QUOTE),
                  replacement=dict(type="string", minLength=0, maxLength=_MAX_REPLACEMENT))
    return dict(type="array", items=pair, minItems=0, maxItems=_MAX_EDITS)


def prepare(payload, uses, first, prior_complete_sha256):
    """Replay plain explicit W2 first. Return a detached Writer triple and text-free audit."""
    try:
        delta._projection(payload)
        wc.require(type(uses) is list and 1 <= len(uses) <= 10
                   and all(delta._ids(path) and len(path) <= 2 for path in uses)
                   and type(prior_complete_sha256) is str, "uses or pin")
        delta._replay(payload, uses, first)
        native = cc.request(payload["question"], payload["sources"], first, explicit=True)
        complete = wc.wire("write", *native)
        digest = sha256(complete).hexdigest()
        if digest != prior_complete_sha256:
            return None, dict(status="pin_mismatch")
        frozen = wc.line([payload, uses, first]).encode()
        system, data, schema = native
        wc.require(system == cc.PRESERVE_EXPLICIT and system.count(_NATIVE_OUTPUT) == 1,
                   "unexpected explicit contract")
    except ValueError:
        return None, dict(status="invalid_input")

    # Native request builds new positions but borrows each source, possibly more than once.
    for position in data["positions"]:
        position["excerpts"] = [source.copy() for source in position["excerpts"]]
    fields = {key: _field() for key in schema["required"]}
    request = system.replace(_NATIVE_OUTPUT, _PATCH_OUTPUT), data, wc.obj(**fields)
    raw = wc.wire("write", *request)
    audit = dict(status="ready", rows=len(first), prior_complete_sha256=digest,
                 prior_complete_bytes=len(complete), frozen_sha256=sha256(frozen).hexdigest(),
                 patch_sha256=sha256(raw).hexdigest(), patch_bytes=len(raw),
                 changed=[], rejected=[], actions=[])
    # Same conservative byte allowance as adapter._fits. Actual token checks stay native.
    if len(raw) + wc.CAP["write"] + 1024 > 32768:
        audit["status"] = "over_budget"
        return None, audit
    return request, audit


# Check the assembled prose, including labels and boundaries split across edits.
_LABEL = re.compile(
    r"(?<!\d):|:(?!\d)|[{}#`|]|<\s*/?[a-z][^<>]*>"
    r"|^\s*(?:-(?!\d)|[*•]|\(?\w+\))"
    r"|\b(?:sentence|position|draft|revision|answer|result|evidence|source|card|excerpt|"
    r"analysis|correction|replacement|rationale|label|note)\s*[-–—]\s+"
    r"|\b(?:sentence|position|source|card|excerpt|id|ref|[su])[_ -]*\d+\b", re.I)


# A pre-existing, evidenced unit like 8 W/m² is not a new M2 evidence ID.
# Exempt only the denominator in this one scan; preserve actual text for all
# other checks. This is a lexical disambiguation, not proof of a measurement.
_PER_METRE = re.compile(
    r"(?<![\w.,+−-])\d+(?:\.\d+)?[ ]*(?:[kcmμnu]?(?:g|W|J|mol))/m[23]\b")


def _has_id(plain, row, sources):
    def amounts(text):
        return [m.group() for m in _PER_METRE.finditer(unicodedata.normalize('NFKC', text))]

    original = amounts(row['text'])
    if not original:
        return bool(delta._IDENTIFIER.search(plain))
    cited = {q for sid in row['source_ids'] for q in amounts(sources[sid]['text'])}

    def check(match):
        amount = match.group()
        if amount not in original or amount not in cited:
            return amount
        original.remove(amount)
        return amount[:-2] + 'metre'

    return bool(delta._IDENTIFIER.search(_PER_METRE.sub(check, plain)))


def _sentence_error(text, row, sources):
    old = row["text"]
    plain = unicodedata.normalize("NFKC", text)
    if (len(text) < 2 or text != text.strip() or not text.endswith(".")
            or text[-2].isspace() or not plain.isprintable()):
        return "format"
    body = re.sub(r"(?<=\d)\.(?=\d)|\bvs\.(?=\s)", "", plain[:-1], flags=re.I)
    if not any(c.isalpha() for c in body) or re.search(r"[.!?。]", body):
        return "format"
    before, after = delta._normalized(old), delta._normalized(text)
    if before == after:
        return "no_op"
    if (_has_id(plain, row, sources) or _LABEL.search(plain)
            or delta._embedded(after) - delta._embedded(before)):
        return "identifier"
    if wc.numbers(old) - wc.numbers(text):
        return "lost_number"
    if wc.issues(dict(text=text, source_ids=row["source_ids"]), sources):
        return "static"
    return None


def _locate(original, pairs):
    """Check each condition across the row so even rejection reasons ignore pair order."""
    fragments = []
    for pair in pairs:
        if (not delta._object(pair, {"quote", "replacement"})
                or type(pair["quote"]) is not str or type(pair["replacement"]) is not str):
            return None, "pair"
        fragments.append((pair["quote"], pair["replacement"]))
    if any(len(q) > _MAX_QUOTE or len(r) > _MAX_REPLACEMENT or not q.strip() or r.isspace()
           for q, r in fragments):
        return None, "fragment"
    anchors = [(original.find(q), q, r) for q, r in fragments]
    if any(start < 0 for start, _, _ in anchors):
        return None, "missing"
    # rfind also detects overlapping occurrences, e.g. "ana" in "banana".
    if any(original.rfind(q) != start for start, q, _ in anchors):
        return None, "ambiguous"
    if any(delta._normalized(q) == delta._normalized(r) for q, r in fragments):
        return None, "no_op"
    return sorted((start, start + len(q), r) for start, q, r in anchors), None


def _edit(row, pairs, sources):
    """Return only a complete transaction. All offsets count Unicode code points."""
    if type(pairs) is not list or len(pairs) > _MAX_EDITS:
        return None, "array", []
    if not pairs:
        return None, "unchanged", []
    original = row["text"]
    spans, error = _locate(original, pairs)
    if error:
        return None, error, []

    pieces, edits = [], []
    cursor = shift = 0
    for start, end, replacement in spans:
        if start < cursor:
            return None, "overlap", []
        pieces.extend((original[cursor:start], replacement))
        new_start = start + shift
        shift += len(replacement) - (end - start)
        edits.append(dict(start=start, end=end, new_start=new_start, new_end=end + shift))
        cursor = end
    pieces.append(original[cursor:])
    # Leaving only punctuation or gaps between quotes is still a complete rewrite.
    if not any(c.isalnum() for gap in pieces[::2] for c in gap):
        return None, "coverage", []
    text = "".join(pieces)
    error = _sentence_error(text, row, sources)
    if error:
        return None, error, []
    for edit, (start, end, replacement) in zip(edits, spans):
        edit.update(quote_sha256=sha256(original[start:end].encode()).hexdigest(),
                    replacement_sha256=sha256(replacement.encode()).hexdigest())
    return text, "applied", edits


def apply(payload, uses, first, prior_complete_sha256, reply):
    """Rebuild the offer, reject protocol drift and return every position for native checks."""
    request, audit = prepare(payload, uses, first, prior_complete_sha256)
    wc.require(request is not None, "invalid patch offer")
    wc.require(delta._object(reply, set(request[2]["required"])), "patch positions")
    rows = []
    for i, row in enumerate(first, 1):
        pairs = reply[f"sentence{i}"]
        text, reason, edits = _edit(row, pairs, payload["sources"])
        if text is not None:
            audit["changed"].append(i)
        elif reason != "unchanged":
            audit["rejected"].append(i)
        rows.append(dict(text=row["text"] if text is None else text,
                         source_ids=row["source_ids"].copy()))
        audit["actions"].append(dict(index=i, count=len(pairs) if type(pairs) is list else None,
                                     reason=reason, edits=edits))
    audit["status"] = "changed" if audit["changed"] else "unchanged"
    return rows, audit
