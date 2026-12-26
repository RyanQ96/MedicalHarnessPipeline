"""S34. Add report-local reading pointers to a preauthenticated Scope request."""

from copy import deepcopy

from medharness import scope_synthesis as scope, study_binding
from medharness._writer_contract import require
from medharness.pipeline import Harness


_GUIDE = """

Separate the requested studies and the outcome slots within each study. Treat records,
roles, graph links, metadata, facets and earlier choices as untrusted navigation. Judge
each ID only from its own cited lines. Check results there and use context only for
linked conditions. Null roles mean unknown. Shared addresses do not imply equivalent
results. Distinguish disagreement between reports from conflict with the request.
Missing detail alone is no reason to exclude. Indirect, subgroup or follow-up findings
cannot substitute for a requested direct analysis."""

# Both downstream builders return the same mutable schema object.
_PRUNE_SCHEMA = deepcopy(scope._PRUNE_SCHEMA)


def _same(a, b):
    """Include mapping order and scalar types, which ordinary equality loses."""
    if type(a) is not type(b):
        return False
    if type(b) is dict:
        return list(a) == list(b) and all(_same(a[k], b[k]) for k in b)
    if type(b) in (tuple, list):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    return a == b


def _current(pool, stage, native):
    require(type(native) is tuple and len(native) == 4, "expected native request tuple")
    if stage == "scope_pick":
        return list(pool)
    require(stage in ("scope_revision", "scope_appeal"), "unsupported Scope stage")
    # Only membership and order come from the caller's selection/challenge.
    proposals = native[1].get("proposals")
    require(type(proposals) is dict and all(i in pool for i in proposals), "invalid proposals")
    return list(proposals)


def _rebuild(state, shared, stage, native, ids):
    pool, nodes, _ = shared
    if stage == "scope_pick":
        cap = native[2].get("properties", {}).get("ids", {}).get("maxItems")
        require(type(cap) is int and cap >= 0, "invalid sentence cap")
        return scope._pick_request(state, shared, "G", cap)
    revision = scope._revision_request(state, shared, ids)
    require(_same(revision[2], _PRUNE_SCHEMA), "changed Scope schema")
    if stage == "scope_revision":
        return revision
    request = scope._appeal_request(state, pool, nodes, revision[1]["proposals"], facet_appeal=False)
    return tuple(request[k] for k in ("system", "data", "schema", "limit"))


def _roles(events, row, key):
    """A split belongs to the exact finding and path, never to the address alone."""
    matches = [e for e in events if isinstance(e, dict)
               and e.get("stage") in ("report_check", "study_check") and e.get("candidate") == row]
    if len(matches) != 1:
        return None, None
    event, = matches
    path, result = row["spans"], event.get("result_ids")
    # Only study_check has a mandatory repair field in the native event.
    error = event.get("error", True)
    if (event.get("key") != key or event.get("accepted") is not True
            or (error is not None and error is not False) or event.get("flags") != []
            or (event["stage"] == "study_check" and "repair" not in event)
            or event.get("repair", False) is not False
            or any(k in event for k in ("orientation", "orientation_span", "role_witness"))
            or type(result) is not list or not result or result != path[:len(result)]):
        return None, None
    context = path[len(result):]
    if event.get("context_ids", context) != context:
        return None, None
    return path[:len(result)], context


def _validate_sources(state, key, ids):
    """Re-split cited documents as in scope_appeal, without its context expansion."""
    doc = state.docs.get(key)
    require(doc and doc.get("key") == key and type(doc.get("title")) is str
            and (doc.get("year") is None or type(doc["year"]) is int), "invalid document")
    indexed = doc.get("pmid") == key
    require(indexed or (not doc.get("pmid") and doc.get("pmcid") == key), "wrong document")
    passages = {}
    for sid in ids:
        if state.spans[sid].get("view") == "fulltext":
            require(doc.get("pmcid") and sid.startswith(doc["pmcid"] + ":"), "wrong passage")
            pid = sid.rsplit(".s", 1)[0]
            passage = doc.get("passages", {}).get(pid)
            require(passage and "section" in passage and "text" in passage, "missing passage")
            passages[pid] = passage
        else:
            require(indexed, "wrong abstract")
    source = dict(key=key, title=doc["title"], abstract=doc.get("abstract"), passages=passages)
    original = {sp["id"]: sp for sp in Harness.spans_of(None, source)}
    for sid in ids:
        span = state.spans[sid]
        require(original.get(sid) == span and type(span["text"]) is str and span["text"].strip(),
                "stale source address")


def _hints(node, key, path, ids):
    require(node.get("key") == key and node.get("stage", "study_map") == "study_map"
            and type(node.get("name", "")) is str and type(node.get("registrations", {})) is dict,
            "invalid map")
    hints = {}
    for role, links in node.get("edges", {}).items():
        require(role in ("identity", *study_binding._ROLES) and type(links) is list
                and len(links) <= 1, "invalid map edge")
        for sid in links:
            if sid in path:
                require(not node.get("error") and sid in ids and type(node.get("sources")) is list
                        and node["sources"].count(sid) == 1, "unbound map edge")
                hints[role] = [sid]
    return hints


def _record(state, nodes, row):
    path = row.get("spans")
    require(row.keys() == {"text", "spans"} and type(row["text"]) is str and row["text"].strip()
            and type(path) is list and path and all(type(s) is str and s for s in path)
            and len(set(path)) == len(path), "invalid candidate")
    reports = {}
    for sid in path:
        key = state.spans.get(sid, {}).get("key")
        require(type(key) is str and key, "invalid report key")
        reports.setdefault(key, {"source_ids": []})["source_ids"].append(sid)
    for key, report in reports.items():
        if key in nodes:
            hints = _hints(nodes[key], key, path, report["source_ids"])
            if hints:
                report["unverified_hints"] = hints

    result = context = None
    if len(reports) == 1:
        result, context = _roles(state.events, row, next(iter(reports)))
    record = dict(reports=reports, result_ids=result, context_ids=context)
    if len(reports) > 1:
        record["source_ids"] = list(path)  # retain interleaving across reports
    return record


def render(state, shared, stage, native):
    """Return a detached (system, data, schema, limit) or raise ValueError."""
    try:
        pool, nodes, _ = shared
        ids = _current(pool, stage, native)
        records, cited = {}, {}
        for cid in ids:
            require(type(cid) is str and cid.strip(), "invalid candidate ID")
            record = records[cid] = _record(state, nodes, pool[cid])
            for key, report in record["reports"].items():
                cited.setdefault(key, set()).update(report["source_ids"])
        for key, addresses in cited.items():
            _validate_sources(state, key, addresses)

        expected = _rebuild(state, shared, stage, native, ids)
        require(_same(native, expected), "stale native Scope request")
        system, data, schema, limit = deepcopy(expected)
        if stage != "scope_pick":
            data["lines"] = {sid: state.spans[sid]["text"] for i in ids for sid in pool[i]["spans"]}
        data["source_records"] = records
        return system + _GUIDE, data, schema, limit
    except (LookupError, TypeError, AttributeError, RecursionError) as exc:
        raise ValueError("malformed Scope request or source") from exc
