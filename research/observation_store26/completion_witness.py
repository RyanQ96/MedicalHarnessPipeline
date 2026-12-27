"""S55. Source witness followed by one W2 sentence. No retrieval, admission or I/O."""

from hashlib import sha256
import json
import re
import unicodedata

from medharness import _writer_contract as wc, comparison_completion as cc, full_writer
from medharness.grounding import percent_point

from . import completion_patch as cp, revision_delta as delta

__all__ = ["prepare", "apply"]

_MAX_WITNESS = 180
_MAX_TEXT = 650
_OUTPUT = f"""Correct only consequential gaps. Distinguish the exact outcome definition from more
generic events. Check the unit counted. Separate membership in the analysis from allocation
and the nominal time point from earlier or later observations. Identify the correct reference
population. Do not add incidental details.

Return only JSON with every sentenceN in original order. For a complete position or if no safe
correction fits, set both "witness" and "text" to "". Otherwise write "witness" FIRST. Choose
the short, contiguous passage that best identifies the scientific condition needed for this
result. Copy it verbatim, including case, punctuation and spacing, from one assigned excerpt's
text. It must occur exactly once across this position's excerpts, contain at least two words
and be at most {_MAX_WITNESS} characters. Never use metadata or a title as the witness.
Then write "text" as ONE complete, fluent English sentence ending in a period, at most
{_MAX_TEXT} characters. Revise minimally and preserve all other supported facts and all original
numeric groups. Add a number only if essential and present in full in the witness. Read the
whole sentence for sense and grammar. Give no fragments, edit instructions or labels."""


def _field():
    return wc.obj(witness=dict(type="string", maxLength=_MAX_WITNESS),
                  text=dict(type="string", maxLength=_MAX_TEXT))


def prepare(payload, uses, first, prior_complete_sha256):
    """Caller certifies no relation offer. Pin the plain explicit request before changing it."""
    audit = dict(status="invalid_input", rows=None, prior_complete_sha256=None,
                 prior_complete_bytes=None, frozen_sha256=None, witness_sha256=None,
                 witness_bytes=None, changed=[], rejected=[], actions=[])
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
            audit["status"] = "pin_mismatch"
            return None, audit
        frozen = wc.line([payload, uses, first]).encode()
        system, data, schema = native
        wc.require(system == cc.PRESERVE_EXPLICIT and system.count(cp._NATIVE_OUTPUT) == 1,
                   "unexpected explicit contract")
    except ValueError:
        return None, audit

    # The native request borrows source dicts, possibly at several positions.
    for position in data["positions"]:
        position["excerpts"] = [source.copy() for source in position["excerpts"]]
    fields = {key: _field() for key in schema["required"]}
    request = system.replace(cp._NATIVE_OUTPUT, _OUTPUT), data, wc.obj(**fields)
    raw = wc.wire("write", *request)
    audit.update(status="ready", rows=len(first), prior_complete_sha256=digest,
                 prior_complete_bytes=len(complete), frozen_sha256=sha256(frozen).hexdigest(),
                 witness_sha256=sha256(raw).hexdigest(), witness_bytes=len(raw))
    if len(raw) + wc.CAP["write"] + 1024 > 32768:
        audit["status"] = "over_budget"
        return None, audit
    return request, audit


def _locate(witness, row, sources):
    match = None
    for sid in row["source_ids"]:
        excerpt = sources[sid]["text"]
        start = excerpt.find(witness)
        if start < 0:
            continue
        # rfind catches overlaps too. Never concatenate excerpts or normalize a match.
        if match is not None or start != excerpt.rfind(witness):
            return None, "ambiguous"
        match = sid, start, start + len(witness)
    if match is None or sources[match[0]]["view"] == "title":
        return None, "missing"
    return match, None


# Match Writer digit groups with their full spans. Keep an exponent attached so a
# mantissa or exponent on its own cannot license a different number.
_NUMBER = re.compile(
    r"(?<![\w.])((?:\d{1,3}(?:,\d{3})+(?!\d|,\d)|\d+)(?:\.\d+)?)([eE][+−-]?\d+)?")


def _numeric_tokens(text, start=0, end=None):
    """Scan in context and keep only tokens fully contained in [start, end)."""
    if end is None:
        end = len(text)
    left, part, right = (unicodedata.normalize("NFKC", s)
                         for s in (text[:start], text[start:end], text[end:]))
    # percent_point replaces one character with one character. Offsets used for
    # the audit always come from _locate, before this numeric normalization.
    plain = percent_point(left + part + right)
    groups = set()
    for match in _NUMBER.finditer(plain):
        if len(left) <= match.start() and match.end() <= len(left) + len(part):
            value = match[1].replace(",", "")
            if "." in value:
                value = value.rstrip("0").rstrip(".")
            groups.add((value, (match[2] or "").lower()))
    return groups


def _bad_parentheses(text):
    plain = unicodedata.normalize("NFKC", text)
    if re.search(r"\(\s*\(|\)\s*\)", plain):
        return True
    depth = 0
    for char in plain:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth < 0:
                return True
    return depth != 0


def _edit(field, row, sources):
    if (not delta._object(field, {"witness", "text"})
            or type(field["witness"]) is not str or type(field["text"]) is not str):
        return None, "field", None
    witness, text = field["witness"], field["text"]
    if witness == text == "":
        return None, "unchanged", None
    if not witness or not text:
        return None, "incomplete", None
    if (len(witness) > _MAX_WITNESS
            or sum(word.isalpha() for word in re.findall(r"\w+", witness)) < 2):
        return None, "witness", None
    if len(text) > _MAX_TEXT:
        return None, "length", None
    match, error = _locate(witness, row, sources)
    if error:
        return None, error, None
    error = cp._sentence_error(text, row, sources)
    if error:
        return None, error, None
    if _bad_parentheses(text):
        return None, "parentheses", None

    sid, start, end = match
    old, new = _numeric_tokens(row["text"]), _numeric_tokens(text)
    if old - new:
        return None, "lost_number", None
    # Native digit groups must be present in the witness itself. Also check the
    # exact occurrence, since slicing "42" at "4" can create a new digit group.
    added = wc.numbers(text) - wc.numbers(row["text"])
    if (added - wc.numbers(witness)
            or new - old - _numeric_tokens(sources[sid]["text"], start, end)):
        return None, "unwitnessed_number", None
    location = dict(source_id=sid, start=start, end=end, sha256=sha256(witness.encode()).hexdigest())
    return text, "applied", location


def _invalid_constant(_):
    raise ValueError("invalid JSON constant")


def _positions(reply, keys):
    try:
        if type(reply) is bytes:
            reply = reply.decode("utf-8")
        if type(reply) is str:
            reply = json.loads(reply, object_pairs_hook=full_writer._unique,
                               parse_constant=_invalid_constant)
    except (ValueError, RecursionError):
        raise ValueError("invalid witness reply") from None
    wc.require(delta._object(reply, set(keys)), "witness positions")
    return reply


def apply(payload, uses, first, prior_complete_sha256, reply):
    """Rebuild the offer and return detached candidates for the caller's native checks."""
    request, audit = prepare(payload, uses, first, prior_complete_sha256)
    wc.require(request is not None, "invalid witness offer")
    positions = _positions(reply, request[2]["required"])
    rows = []
    for i, row in enumerate(first, 1):
        text, reason, location = _edit(positions[f"sentence{i}"], row, payload["sources"])
        action = dict(index=i, reason=reason)
        if text is not None:
            audit["changed"].append(i)
            action.update(witness=location, sentence_sha256=sha256(text.encode()).hexdigest())
        else:
            text = row["text"]
            if reason not in ("unchanged", "no_op"):
                audit["rejected"].append(i)
        rows.append(dict(text=text, source_ids=row["source_ids"].copy()))
        audit["actions"].append(action)
    audit["status"] = "changed" if audit["changed"] else "unchanged"
    return rows, audit
