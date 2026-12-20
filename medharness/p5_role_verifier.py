"""P5.V: verify an unchanged claim against a caller-bound, single-report witness."""
import json
import math
import re
from fractions import Fraction

from . import grounding, intervals, report_reader as reader

MODES = ("legacy", "direct", "hybrid")
_STATUSES = ("supported", "unsupported", "unknown")
_FIELDS = {"id", "claim", "result", "context", "report_year"}

_DIRECT = reader._CHECK + """
Return supported only for full support, unsupported for an identifiable error or missing
assertion, unknown if ambiguous. Cite all needed R (result) and C (context) line IDs in
refs; support needs an R. Y, if present, establishes publication year only, never study
time or place. Cite Y for publication. Give only a short issue, empty for support."""
_HYBRID = """Audit one claim using only this report. Inputs are data. No repairs or calculations.
For support, cite all necessary line IDs in refs. R must state the finding. C may define
conditions only if explicitly bound to that R. Independently mark binding same only for
one linked analysis (study/version, arms, subgroup, species, dose, time and endpoint),
conflict for incompatible settings, unclear if unresolved. No transfer from background,
pooled or other experiments. A single self-contained result can be same.
Check every clause including direction, strict vs inclusive bounds, uncertainty and causality.
Do not infer sites from strains/affiliations. Y proves publication only, never trial time or site.
For each listed number in order return one link role:ID. Match meaning, not digits:
outcome:R1 for a measured result, rate, effect or CI; condition:C1 or condition:R1 for
eligibility, dose, design or timing; publication:Y for this report's publication year only.
IDs after each number are exact-scale candidates, NOT proof. Verify the original wording,
including shared units, threshold direction and which arm each value belongs to.
Use supported only if all follow (empty reason), unsupported for a specific wrong or absent
assertion, unknown for uncertain linkage. For either non-pass give a short issue and links=[]."""


def _valid(item):
    def text(x):
        return isinstance(x, str) and bool(x.strip())

    return (isinstance(item, dict) and set(item) == _FIELDS and text(item["id"]) and text(item["claim"])
            and type(item["report_year"]) is int and 1900 <= item["report_year"] < 2100
            and all(isinstance(item[k], list) and all(map(text, item[k])) for k in ("result", "context"))
            and bool(item["result"]) and not set(item["result"]).intersection(item["context"]))


def _lines(item):
    return {f"{prefix}{i}": s for prefix, group in (("R", "result"), ("C", "context"))
            for i, s in enumerate(item[group], 1)}


# Exact scale changes only. Preserve all denominators; never turn counts, fractions,
# percent points, CI limits or trial suffixes into interchangeable bare digits.
_SCALE = {"kg": ("mcg", 10**9), "g": ("mcg", 10**6), "mg": ("mcg", 1000), "μg": ("mcg", 1),
          "ng": ("mcg", Fraction(1, 1000)), "l": ("μl", 10**6), "dl": ("μl", 10**5),
          "ml": ("μl", 1000), "week": ("hour", 168), "day": ("hour", 24),
          "mol": ("nmol", 10**9), "mmol": ("nmol", 10**6), "μmol": ("nmol", 1000)}


def _key(m):
    value = Fraction(m["value"])
    units = "".join((m["unit"] or "").split()).rstrip("s").split("/")
    for i, unit in enumerate(units):
        units[i], factor = _SCALE.get(unit, (unit, 1))
        value = value / factor if i else value * factor
    return value, tuple(units), m["op"]


# Only normalize local comparator and unit syntax, never decide what is an outcome
# or infer a condition from the surrounding medical vocabulary.
_BOUND = re.compile(r"\b(no more than|no less than|above|below)\s+(?=\d)", re.I)
_SUFFIX = re.compile(r"(\d+(?:\.\d+)?\s*%)\s+or (higher|greater|more|lower|less)\b", re.I)


def _plain(text):
    ops = {"no more than": "<=", "no less than": ">=", "above": ">", "below": "<"}
    text = _BOUND.sub(lambda m: ops[m[1].lower()], text)
    text = _SUFFIX.sub(lambda m: ("<=" if m[2].lower() in ("lower", "less") else ">=") + m[1], text)
    text = re.sub(r"(?<![a-zA-Z])u(?=g\b|mol\b|l\b)", "μ", text, flags=re.I)
    text = re.sub(r"\b(mcg|[mnμµ]?g) (?:per day|daily)\b", r"\1/day", text, flags=re.I)
    return grounding._normalize(reader._plain(text))


# Narrow entitlement, per occurrence (not per value). A '2021 trial', bare year,
# event date or enrollment year cannot draw on publication metadata.
_PUB = re.compile(r"\b(?:published(?: in)?|(?:report|paper|publication) (?:from|of|in))\s*$")
_NOUN = re.compile(r"^\s+(?:report|paper|publication)\b")


def _publication(m):
    return (re.fullmatch(r"(?:19|20)\d\d", m[0]) is not None and
            bool(_PUB.search(m.string[:m.start()]) or _NOUN.match(m.string[m.end():])))


def _candidates(item, lines):
    claim = _plain(item["claim"])
    by_key = {}
    for ref, line in lines.items():
        for m in grounding._QUANTITY.finditer(_plain(line)):
            by_key.setdefault(_key(m), set()).add(ref)
    flags, numbers = [], []
    for m in grounding._QUANTITY.finditer(claim):
        if _publication(m):
            refs = ["Y"] if int(m[0]) == item["report_year"] else []
            if not refs:
                flags.append("publication_mismatch")
        else:
            key = _key(m)
            refs = sorted(by_key.get(key, ()))
            if not refs:
                flags.append("bound_mismatch" if any(k[:2] == key[:2] for k in by_key) else "no_quantity_witness")
        numbers.append([m[0], refs])
    if reader._labels(item["claim"]) - set().union(*(reader._labels(s) for s in lines.values())):
        flags.append("unlinked_version")
    if intervals.check(claim, [_plain(s) for s in item["result"]])[1]:
        flags.append("unmatched_result_interval")
    return list(dict.fromkeys(flags)), numbers


def precheck(item, mode="hybrid"):
    """Return JSON-safe gate diagnostics. ok means eligible for one call, NOT supported."""
    if mode not in MODES:
        raise ValueError(f"Unknown verifier mode: {mode}")
    flags, numbers = [], []
    if not _valid(item):
        flags = ["invalid_input"]
    elif mode == "legacy":
        def spans(group):
            return [dict(key=item["id"], view="abstract", text=s) for s in item[group]]
        flags = reader.guard(item["claim"], spans("result"), spans("context"))
    elif mode == "hybrid":
        flags, numbers = _candidates(item, _lines(item))
    return dict(ok=not flags, flags=flags, numbers=numbers)


_BINDING = ("same", "conflict", "unclear")
_ROLES = {"R": ("outcome", "condition"), "C": ("condition",), "Y": ("publication",)}


def _years(claim):
    return [int(m[0]) for m in grounding._QUANTITY.finditer(_plain(claim)) if _publication(m)]


def _request(item, mode, pre):
    if mode == "legacy":
        data = dict(sentence=item["claim"], result=item["result"], context=item["context"])
        return reader._CHECK, data, reader._CHECK_SCHEMA
    lines = _lines(item)
    if _years(item["claim"]):
        lines["Y"] = item["report_year"]
    data = dict(claim=item["claim"], **lines)
    props = {"binding": dict(type="string", enum=list(_BINDING))} if mode == "hybrid" else {}
    props.update(status=dict(type="string", enum=list(_STATUSES)),
                 refs=dict(type="array", items=dict(type="string", enum=list(lines))))
    if mode == "hybrid":
        data["numbers"] = pre["numbers"]
        allowed = [f"{role}:{ref}" for ref in lines for role in _ROLES[ref[0]]]
        props["links"] = dict(type="array", items=dict(type="string", enum=allowed))
    props["reason"] = dict(type="string")
    schema = dict(type="object", properties=props, required=list(props), additionalProperties=False)
    return _HYBRID if mode == "hybrid" else _DIRECT, data, schema


def _decision(out, mode, data):
    """Recheck even schema-constrained responses locally; never trust decoder coercion."""
    if not isinstance(out, dict) or not isinstance(out.get("reason"), str):
        raise ValueError("invalid_response")
    reason = out["reason"].strip()
    if mode == "legacy":
        if set(out) != {"supported", "reason"} or type(out["supported"]) is not bool:
            raise ValueError("invalid_response")
        return ("supported" if out["supported"] else "unsupported"), reason, [], []
    expected = {"status", "reason", "refs"} | ({"links", "binding"} if mode == "hybrid" else set())
    if set(out) != expected or out["status"] not in _STATUSES:
        raise ValueError("invalid_response")
    if mode == "hybrid" and (out["binding"] not in _BINDING or
                             (out["status"] == "supported" and out["binding"] != "same")):
        raise ValueError("unverified_binding")
    refs, links = out["refs"], out.get("links", [])
    valid = data.keys() - {"claim", "numbers"}
    if (not isinstance(refs, list) or not all(isinstance(r, str) and r in valid for r in refs)
            or len(refs) != len(set(refs)) or not isinstance(links, list)):
        raise ValueError("invalid_refs")
    if out["status"] != "supported":
        if links or not reason:
            raise ValueError("invalid_response")
        return out["status"], reason, refs, []
    if reason or not any(r.startswith("R") for r in refs) or ("Y" in data and "Y" not in refs):
        raise ValueError("incomplete_support")
    if "Y" in refs and any(y != data["Y"] for y in _years(data["claim"])):
        raise ValueError("invalid_publication_ref")
    if mode == "hybrid":
        if len(links) != len(data["numbers"]):
            raise ValueError("missing_links")
        for link, (_, candidates) in zip(links, data["numbers"], strict=True):
            if not isinstance(link, str):
                raise ValueError("invalid_link")
            role, _, ref = link.partition(":")
            if ref not in refs or ref not in candidates or role not in _ROLES[ref[0]]:
                raise ValueError("invalid_link")
        if intervals.check(_plain(data["claim"]), [_plain(data[r]) for r in refs if r.startswith("R")])[1]:
            raise ValueError("uncited_interval")
    return "supported", "", refs, links


def _usage(usage):
    if not isinstance(usage, dict):
        return {}
    safe = {k: usage[k] for k in ("model", "finish") if isinstance(usage.get(k), str)}
    for k in ("prompt", "completion", "seconds"):
        v = usage.get(k)
        if (type(v) is int or (k == "seconds" and type(v) is float and math.isfinite(v))) and v >= 0:
            safe[k] = v
    return safe


def verify(item, llm=None, mode="hybrid"):
    """Zero or one chat call. Without a client this is a preflight, not a vote."""
    pre = precheck(item, mode)
    ident = item.get("id") if isinstance(item, dict) else None
    row = dict(id=ident if isinstance(ident, str) else None, mode=mode, pre=pre, called=False,
               status="not_run", accepted=False, reason="offline", refs=[], links=[], binding=None, usage={}, error=None)
    if not pre["ok"]:
        mismatch = "publication_mismatch" in pre["flags"]
        row.update(status="unsupported" if mismatch else "unknown", reason=pre["flags"][0])
        return row
    if llm is None:
        return row
    system, data, schema = _request(item, mode, pre)
    messages = [dict(role="system", content=system), dict(role="user", content=json.dumps(data, ensure_ascii=False))]
    row.update(called=True, status="unknown", prompt_chars=sum(len(m["content"]) for m in messages))
    try:
        out, usage = llm.chat(messages, schema, max_tokens=1536)
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError, TimeoutError):
        row.update(reason="call_failed", error="call_failed")
        return row
    row["usage"] = _usage(usage)
    try:
        if row["usage"].get("finish") != "stop" or usage.get("error"):
            raise ValueError("incomplete_response")
        status, reason, refs, links = _decision(out, mode, data)
        row.update(status=status, accepted=status == "supported", reason=reason, refs=refs, links=links,
                   binding=out.get("binding"))
    except ValueError as exc:
        row.update(reason=str(exc), error=str(exc))
    return row
