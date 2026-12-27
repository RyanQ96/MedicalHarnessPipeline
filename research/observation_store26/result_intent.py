"""S52. Plan the requested result and study scope inside W1, then erase both."""

from hashlib import sha256
import json

from medharness import _writer_contract as wc, full_writer

from . import adapter, requested_result
from .comparison_no_prose import _plain

__all__ = ["prepare", "expand"]

_S51_SYSTEM_SHA256 = "52d64119035368d1effc48b0d26aa673bb8f84d7e13df4ba92eef37a95c11a12"
_OLD = "Each entry has two fields."
_FOCUS_LIMIT = 96
_SCOPES = ("within_study", "across_studies")
_CONTRACT = f"""Each entry has four fields in this order.
Before choosing cards for this sentence, plan the result the question asks for.
First write focus, a short noun phrase of at most {_FOCUS_LIMIT} characters naming the specific requested
outcome or statistic, including any time or analysis needed to distinguish it. Include no finding,
unsupported data, instructions or rationale.
Next write scope. Use across_studies only to interpret results across distinct studies. Use
within_study otherwise, including for comparisons within one study. Multiple reports can describe
one study and one report can describe several studies. Never force a comparison.
These two fields are planning notes only and provide no evidence. Then choose uses and write text."""


def _check_s51(system, payload, wire):
    """Refuse repinned contract drift. This reference shape is never sent."""
    wc.require(sha256(system.encode()).hexdigest() == _S51_SYSTEM_SHA256
               and system.count(_OLD) == 1, "S51 instruction drift")
    ids = [card["id"] for card in payload["cards"]]
    row = wc.obj(uses=dict(type="array", minItems=1, maxItems=min(2, len(ids)),
                           items=adapter._enum(ids)),
                 text=dict(type="string", minLength=1))
    row["required"] = ["text", "uses"]
    expected = wc.obj(sentences=dict(type="array", minItems=1, maxItems=10, items=row))
    wc.require(wire == wc.wire("write", system, payload, expected), "S51 body or schema drift")


def prepare(payload, native_writer_sha256, s51_writer_sha256):
    """Replay both pins and return a detached W1 triple or None, plus metrics."""
    try:
        wc.require(type(s51_writer_sha256) is str, "pin type")
        prior, audit = requested_result.prepare(payload, native_writer_sha256)
        if prior is None:
            return None, audit
        prior_wire = wc.wire("write", *prior)
        digest = sha256(prior_wire).hexdigest()
        wc.require(audit == dict(status="ready", writer_sha256=digest), "S51 replay")
        if digest != s51_writer_sha256:
            return None, dict(status="pin_mismatch")

        # S51 supplies a fresh native B schema and a detached, lossless projection.
        system, body, schema = prior
        _check_s51(system, payload, prior_wire)
        item = schema["properties"]["sentences"]["items"]
        item["properties"] = dict(focus=adapter._literal(_FOCUS_LIMIT, True),
                                  scope=adapter._enum(_SCOPES), **item["properties"])
        item["required"] = ["focus", "scope", *item["required"]]
        request = system.replace(_OLD, _CONTRACT, 1), body, schema
        wire = wc.wire("write", *request)
        if not adapter._fits(wire, "write"):
            return None, dict(status="writer_limit")
        return request, dict(status="ready", native_writer_sha256=native_writer_sha256,
                             s51_writer_sha256=digest, writer_sha256=sha256(wire).hexdigest(),
                             writer_bytes=len(wire))
    except adapter._INVALID:
        return None, dict(status="invalid_input")


def expand(payload, native_writer_sha256, s51_writer_sha256, draft):
    """Strip only focus and scope. Invalid replay or syntax fails the entire draft."""
    request, audit = prepare(payload, native_writer_sha256, s51_writer_sha256)
    wc.require(request is not None, "invalid frozen Writer request")
    _, body, schema = request
    spec = schema["properties"]["sentences"]
    fields = spec["items"]["properties"]
    # S51 validates a nonempty, single-report path for every U.
    reports = {c["id"]: body["sources"][c["source_ids"][0]]["record_id"]
               for c in body["cards"]}
    try:
        if type(draft) is bytes:
            draft = draft.decode("utf-8")
        if type(draft) is str:
            draft = json.loads(draft, object_pairs_hook=full_writer._unique)
            audit["order_source"] = "raw_json"
        else:
            audit["order_source"] = "decoded_dict"
        wc.require(_plain(draft) and type(draft) is dict and draft.keys() == {"sentences"},
                   "draft object")
        rows = draft["sentences"]
        wc.require(type(rows) is list and spec["minItems"] <= len(rows) <= spec["maxItems"],
                   "sentence count")
        sentences, metrics = [], []
        for position, row in enumerate(rows, 1):
            wc.require(type(row) is dict and row.keys() == fields.keys(), "fields")
            focus, scope, uses, text = row["focus"], row["scope"], row["uses"], row["text"]
            # _matches checks array maxima but not minima. Native uses permits repeats.
            wc.require(adapter._matches(fields["focus"], focus) and focus.strip()
                       and adapter._matches(fields["scope"], scope)
                       and uses and adapter._matches(fields["uses"], uses)
                       and type(text) is str and text.strip(), "sentence")
            text.encode("utf-8")

            native = row.copy()
            del native["focus"], native["scope"]
            native["uses"] = uses.copy()
            sentences.append(native)

            count = len({reports[u] for u in uses})
            metrics.append(dict(position=position, scope=scope, focus_length=len(focus),
                                focus_sha256=sha256(focus.encode("utf-8")).hexdigest(),
                                emitted_order=list(row), unique_report_count=count,
                                across_single_report=scope == "across_studies" and count == 1))
        return dict(sentences=sentences), dict(audit, rows=metrics)
    except adapter._INVALID:
        raise ValueError("invalid Writer draft") from None
