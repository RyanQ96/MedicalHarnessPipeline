"""S64. Compare two pre-verification Study Maps on one ordered source window."""

from collections import defaultdict
import re

from medharness import report_reader, study_binding

from .result_coverage import _Invalid, _error, _id, _ids, _list, _require
from .sibling_ledger import _FIELDS, _Proposal, _hash, _numbers

__all__ = ["pair"]


def _text(value):
    _require(type(value) is str and value.strip(), "invalid_text")
    value.encode("utf-8")
    return value


def _header(node):
    _require(type(node) is dict and node.keys() == _FIELDS["study_map"], "invalid_fields")
    _require(node["stage"] == "study_map", "invalid_stage")
    _require(not _error(node), "map_error")
    _id(node["key"])
    _ids(node["sources"], "invalid_sources", nonempty=True)
    _list(node["findings"], "invalid_findings")


def _window(node, spans):
    _require(type(spans) is dict, "invalid_spans")
    window = {}
    for sid in node["sources"]:
        sp = spans.get(sid)
        _require(type(sp) is dict and sp.get("id") == sid, "invalid_span")
        _require(sp.get("key") == node["key"], "mixed_sources")
        view = sp.get("view")
        _require(view in ("title", "abstract", "fulltext"), "invalid_view")
        address = re.fullmatch(r"(.+)#(t|a[0-9]+)", sid)
        if address:
            expected = "title" if address[2] == "t" else "abstract"
            _require((node["key"], view) == (address[1], expected), "span_address")
        # No unrelated span or extra metadata participates in native resolution.
        window[sid] = dict(id=sid, key=node["key"], view=view, text=_text(sp.get("text")))
    return window


def _links(edges, path):
    return {role: edges[role].copy() for role in sorted(edges) if edges[role][0] in path}


def _validate(node, window):
    edges = node["edges"]
    _require(type(edges) is dict and edges.keys() <= {"identity", *study_binding._ROLES},
             "invalid_edges")
    _require(type(node["name"]) is str and bool(node["name"]) == ("identity" in edges),
             "invalid_identity")
    # Round-trip only the report hints. Never reparse, trim or limit the findings.
    positions = {sid: i for i, sid in enumerate(window, 1)}
    hints = dict(name=node["name"])
    for role, ids in edges.items():
        _require(len(_ids(ids, "invalid_edge")) == 1 and ids[0] in window, "invalid_edge")
        hints[role] = positions[ids[0]]
    native = study_binding.graph(list(window.values()), hints)
    _require(native["edges"] == edges and native["name"] == node["name"], "invalid_role_anchor")
    _require(type(node["registrations"]) is dict
             and node["registrations"] == native["registrations"], "invalid_registrations")

    for row in node["findings"]:
        fields = {"text", "result", "context"}
        _require(type(row) is dict and fields <= row.keys() <= fields | {"bindings"},
                 "invalid_finding")
        _text(row["text"])
        result = _ids(row["result"], "invalid_result", nonempty=True)
        context = _ids(row["context"], "invalid_context")
        path = result + context
        _require(set(path) <= window.keys(), "outside_sources")
        _require(set(result).isdisjoint(context), "result_in_context")
        _require(all(window[i]["view"] != "title" for i in result), "title_result")
        if "bindings" in row:
            _require(type(row["bindings"]) is dict and row["bindings"] == _links(edges, path),
                     "binding_drift")


def _flags(flags):
    # Native unlinked_name flags can include a literal from the proposal.
    return [f if ":" not in f else f.split(":", 1)[0] + ":sha256:" + _hash(f.split(":", 1)[1])
            for f in flags]


def _resolve(node, row, window):
    results, contexts, flags = study_binding.witness(node, row, window)
    result = tuple(s["id"] for s in results)
    context = tuple(s["id"] for s in contexts)
    path = result + context
    _require(list(result) == row["result"] and list(context[:len(row["context"])]) == row["context"]
             and len(path) == len(set(path)) and set(path) <= window.keys()
             and all(window[s["id"]] == s for s in results + contexts), "invalid_witness")
    return _Proposal(node["key"], row["text"], result, context), _flags(flags)


def _inventory(proposal, window):
    positions = defaultdict(list)
    for sid in proposal.result:
        for value, offsets in _numbers(window[sid]["text"]):
            positions[value].append(dict(id=sid, offsets=offsets))
    occurrences = []
    for value, offsets in _numbers(proposal.text):
        matches = positions.get(value, [])
        occurrences.append(dict(value=value, proposal_offsets=offsets, source_positions=matches,
                                repeated=len(matches) > 1))
    values = list(dict.fromkeys(item["value"] for item in occurrences))
    return dict(occurrences=occurrences, proposal_values=values, result_values=list(positions),
                matched_values=[v for v in values if v in positions],
                proposal_only=[v for v in values if v not in positions],
                result_only=[v for v in positions if v not in values],
                repeated_source_values=[v for v, hits in positions.items() if len(hits) > 1])


def _delta(original, other):
    left, right = set(original), set(other)
    return dict(shared=[v for v in original if v in right],
                omitted=[v for v in original if v not in right],
                additional=[v for v in other if v not in left])


def _relation(original, other):
    if original == other:
        return "exact"
    left, right = set(original), set(other)
    if left == right:
        return "reordered"
    if right < left:
        return "subset"
    if right > left:
        return "superset"
    return "partial"


def _duplicates(proposal, surfaces):
    # S63 raw identity is literal text + ordered flattened path, even across splits.
    return {side: list(rows.get(proposal.surface, ())) for side, rows in surfaces.items()}


def _record(node, i, resolved, window, surfaces):
    proposal, flags = resolved
    row = node["findings"][i]
    path = list(proposal.surface[1])
    return dict(proposal.record(), index=i, declared_context_ids=row["context"].copy(),
                path_ids=path, flags=flags, flag_free=not flags,
                bindings=_links(node["edges"], row["result"] + row["context"]),
                resolved_bindings=_links(node["edges"], path),
                duplicates=_duplicates(proposal, surfaces), numbers=_inventory(proposal, window))


def _on_guided_path(guided, original, text, window, surfaces):
    fixed = original._replace(text=text)
    result, context = list(fixed.result), list(fixed.context)
    # Run the standard guard on exactly these excerpts. A separate witness may
    # attach more evidence. Its flags are never substituted for the fixed guard.
    guard = report_reader.guard(text, [window[i] for i in result], [window[i] for i in context])
    row = dict(text=text, result=result, context=context)
    observed, flags = _resolve(guided, row, window)
    drift = observed != fixed
    return dict(result_ids=result, context_ids=context, guard_flags=_flags(guard),
                witness_context_ids=list(observed.context), witness_flags=flags,
                path_drift=drift, flag_free=not (guard or flags or drift),
                duplicates=_duplicates(fixed, surfaces))


def _compare(guided, blind, window, index):
    # Other rows are indexed solely for duplicate detection. Only the selected
    # guided row determines which blind rows enter the comparison.
    surfaces = {"guided": defaultdict(list), "blind": defaultdict(list)}
    resolved = {}
    for side, node in (("guided", guided), ("blind", blind)):
        for i, row in enumerate(node["findings"]):
            proposal, flags = _resolve(node, row, window)
            surfaces[side][proposal.surface].append(i)
            resolved[side, i] = proposal, flags

    original, _ = resolved["guided", index]
    selected = _record(guided, index, resolved["guided", index], window, surfaces)
    overlaps, exact_groups = [], defaultdict(list)
    for i in range(len(blind["findings"])):
        proposal, _ = resolved["blind", i]
        ids = _delta(original.result, proposal.result)
        if not ids["shared"]:
            continue
        record = _record(blind, i, resolved["blind", i], window, surfaces)
        exact = proposal.result == original.result
        record.update(result_relation=_relation(original.result, proposal.result),
                      exact_result=exact, shared_result_ids=ids["shared"],
                      omitted_result_ids=ids["omitted"], additional_result_ids=ids["additional"],
                      same_text=proposal.text == original.text,
                      same_path=proposal.surface[1] == original.surface[1],
                      same_text_path=proposal.surface == original.surface,
                      same_context=proposal.context == original.context,
                      numeric_delta={k: _delta(selected["numbers"][k], record["numbers"][k])
                                     for k in ("proposal_values", "result_values", "matched_values")},
                      on_guided_path=None)
        if exact:
            exact_groups[proposal].append(i)
            record["on_guided_path"] = _on_guided_path(
                guided, original, proposal.text, window, surfaces)
        overlaps.append(record)

    exact = [r for r in overlaps if r["exact_result"]]
    summary = dict(literal_overlap=bool(overlaps), overlap_indices=[r["index"] for r in overlaps],
                   exact_result_indices=[r["index"] for r in exact],
                   exact_alias_groups=list(exact_groups.values()), unique_exact_row=len(exact) == 1,
                   unique_graph_candidate=len(exact_groups) == 1,
                   native_flag_free_indices=[r["index"] for r in exact if r["flag_free"]],
                   guided_path_flag_free_indices=[r["index"] for r in exact
                                                  if r["on_guided_path"]["flag_free"]])
    return dict(ok=True, key=guided["key"], sources=list(window), guided=selected,
                blind=overlaps, summary=summary)


def pair(guided, blind, spans, index) -> dict:
    """Compare one zero-based guided finding with every intersecting blind finding."""
    try:
        _header(guided)
        _header(blind)
        _require(guided["key"] == blind["key"], "different_document")
        _require(guided["sources"] == blind["sources"], "different_window")
        _require(type(index) is int and 0 <= index < len(guided["findings"]), "invalid_index")
        window = _window(guided, spans)
        _validate(guided, window)
        _validate(blind, window)
        return _compare(guided, blind, window, index)
    except _Invalid as exc:
        return dict(ok=False, code=str(exc))
    except (KeyError, AttributeError, IndexError, TypeError, ValueError, RecursionError, ArithmeticError):
        return dict(ok=False, code="malformed_input")
