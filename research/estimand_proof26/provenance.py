"""Replay an existing atomic check in the pre-synthesis event prefix."""
from medharness import report_reader, study_binding as sb, study_direction
from medharness.pipeline import Harness
from research.context_witness26.provenance import only, require


def prefix(events):
    """Keep event numbers one-based. Only the paper order can come from scope_pool."""
    require(type(events) is list, "events")
    for i, event in enumerate(events):
        require(i < 16384, "event limit")
        stage = event["stage"]
        if stage in ("scope_review", "scope_pool"):
            pool = event
            if stage == "scope_review":
                pool = events[i+1] if i + 1 < len(events) else {}
            valid = pool.get("stage") == "scope_pool" and pool.get("error") is None
            return events[:i], pool.get("new_reports") if valid else None
        if stage in ("scope_pick", "scope_merge") or stage.startswith("full_writer"):
            return events[:i], None
    return events, None


def _events(events, stage):
    return [(n, e) for n, e in enumerate(events, 1) if e["stage"] == stage]


def _fields(event, *keys):
    # Native timings and usage are immaterial. Reject alternate proof fields.
    require(event["error"] is None and event.keys() - {"seconds", "usage"}
            == {"stage", "error", *keys}, "event fields")


def _window(state, key, read, node):
    """Rebuild report_reader.read's window and invert the graph's local addresses."""
    _fields(read, "key", "sources")
    lines, left = [], 7200
    for sp in Harness.spans_of(None, dict(state.docs[key], passages={})):
        if 0 < len(sp["text"]) <= min(left, 1600):
            require(state.spans[sp["id"]] == sp, "window drift")
            lines.append(sp)
            left -= len(sp["text"])
    index = {sp["id"]: i for i, sp in enumerate(lines, 1)}
    require(any(sp["view"] == "abstract" for sp in lines)
            and read["sources"] == list(index), "reader window")
    require(type(node["findings"]) is list and len(node["findings"]) <= 7, "findings")
    roles = {role: index[only(ids, "edge")] for role, ids in node["edges"].items()}
    findings = [dict(text=f["text"], result=[index[s] for s in f["result"]],
                     context=[index[s] for s in f["context"]]) for f in node["findings"]]
    expected = sb.graph(lines, dict(roles, name=node["name"], findings=findings))
    _fields(node, *expected)
    require(all(node[k] == v for k, v in expected.items()), "graph drift")
    return lines


def _options(before, boundary, papers, docs):
    """Reproduce bind and prepare's two distinct address spaces at the pick."""
    reads = _events(before, "report_read")
    maps = _events(before, "study_map")
    nodes = {e["key"]: e for _, e in maps}
    require([e["key"] for _, e in reads] == list(nodes) and len(maps) == len(nodes)
            and all(docs[key]["key"] == key for key in nodes), "map order")
    if boundary is None:
        return {f"P{i}R{j}": (key, f) for i, (key, node) in enumerate(nodes.items(), 1)
                for j, f in enumerate(node["findings"], 1)}

    # new_reports includes old papers and skipped slots. Never renumber the subset.
    scope = before[boundary - 1]
    require(type(papers) is list and 1 <= len(papers) <= 8 and len(set(papers)) == len(papers)
            and all(type(key) is str and key and docs[key]["pmid"] == key for key in papers)
            and scope.get("error") is None and scope["papers"] == papers, "scope slate")
    if "added" in scope:
        require(scope["added"] == [key for key in papers if key not in scope["before"]], "scope additions")
    prior = {e["key"] for i, e in reads if i < boundary}
    fresh = [key for key in papers if key in nodes and key not in prior]
    require(fresh == [e["key"] for i, e in reads if i > boundary]
            == [e["key"] for i, e in maps if i > boundary], "scope read order")
    represented = {e["key"] for e in before if e["stage"] in ("report_check", "study_check")
                   and e["accepted"]}
    return {f"U{i}R{j}": (key, f) for i, key in enumerate(papers)
            if key in nodes and (key not in prior or key not in represented)
            for j, f in enumerate(nodes[key]["findings"])}


def _selected(events, papers, docs, number, mapped, cid):
    """Each pass emits its original (non-repair) checks in study_pick order."""
    scopes = _events(events, "scope_selection")
    require(len(scopes) <= 1, "scope count")
    boundary = scopes[0][0] if scopes else len(events) + 1
    late = number > boundary
    picks = _events(events, "study_pick")
    k, pick = only([(i, e) for i, e in picks if (i > boundary) == late], "pick count")
    _fields(pick, "selected")
    ids = pick["selected"]
    require(type(ids) is list and mapped < k < number <= k + len(ids)
            and (not late or len(ids) <= 6) and len(set(ids)) == len(ids)
            and ids[number - k - 1] == cid
            and sum(e["selected"].count(cid) for _, e in picks) == 1, "selection")
    require(sum(e.get("candidate_id") == cid for e in events
                if e["stage"] in ("study_check", "study_repair")) == 1, "check lineage")
    batch = [i for i, e in _events(events, "study_check")
             if (i > boundary) == late and e["repair"] is not True]
    require(batch == list(range(k + 1, k + 1 + len(ids))), "check order")
    options = _options(events[:k-1], boundary if late else None, papers, docs)
    for selected, i in zip(ids, batch, strict=True):
        check = events[i-1]
        require(selected in options and check["candidate_id"] == selected
                and check["repair"] is False, "selected address")
        key, finding = options[selected]
        require(check["key"] == key and check["result_ids"] == finding["result"]
                and check["candidate"]["text"] == finding["text"], "selected finding")
    return k, options[cid][1]


def _direction(check, text, result, context):
    config = {"study_binding": {"question_conditioned": True, "direction_selection": True}}
    data, _ = study_direction.prepare(config, text, result, context)
    response = check["response"]
    require(data and check["orientation"] == "match"
            and study_direction.validate(data, response, text, result, context) == "match",
            "orientation")
    line = data["source_options"][response["source_id"]]["line"]
    require(check["orientation_span"] == result[line-1]["id"], "orientation address")


def checked(state, events, papers, row):
    """Require one direct proof for the exact original text and ordered path."""
    path, text = row["spans"], row["text"]
    key = state.spans[path[0]]["key"]
    r, read = only([(i, e) for i, e in _events(events, "report_read") if e["key"] == key], "read count")
    m, node = only([(i, e) for i, e in _events(events, "study_map") if e["key"] == key], "map count")
    lines = _window(state, key, read, node)
    require(r < m and set(path) <= set(read["sources"])
            and not any(e["stage"] == "scope_selection" for e in events[r:m-1]), "reader lineage")
    n, check = only([(i, e) for i, e in enumerate(events, 1)
                     if e["stage"] in ("study_check", "report_check") and e["candidate"] == row],
                    "check count")
    response, ids = check["response"], check["result_ids"]
    require(check["key"] == key and check["accepted"] is True and check["flags"] == []
            and type(response) is dict and response["supported"] is True
            and type(response["reason"]) is str and type(ids) is list
            and 1 <= len(ids) <= 4 and path[:len(ids)] == ids, "invalid check")
    tail = path[len(ids):]
    result = [state.spans[s] for s in ids]
    context = [state.spans[s] for s in tail]
    fields = {"key", "accepted", "flags", "response", "result_ids", "candidate"}
    proof = dict(report=key, read_event=r, map_event=m, check_event=n, stage=check["stage"])
    if check["stage"] == "study_check":
        fields.update(("candidate_id", "repair"))
        cid = check["candidate_id"]
        pick, finding = _selected(events, papers, state.docs, n, m, cid)
        require(sum(f["text"] == text for f in node["findings"]) == 1
                and sb.witness(node, finding, state.spans) == (result, context, []), "study witness")
        proof.update(candidate_id=cid, pick_event=pick)
        if "orientation" in check:
            fields.update(("orientation", "orientation_span"))
            _direction(check, text, result, context)
    else:
        # inspect_report checks its own proposals before mapping. No study ID or pick.
        fields.add("context_ids")
        require(r < n < m and n - r <= 5 and check["context_ids"] == tail
                and all(e["stage"] == "report_check" and e["key"] == key for e in events[r:n]),
                "report order or context")
        numbers = {sp["id"]: i for i, sp in enumerate(lines, 1)}
        proposal = dict(text=text, result=[numbers[s] for s in ids],
                        context=[numbers[s] for s in tail[:4]])
        require(report_reader.proposal(lines, proposal) == (text, result, context[:4])
                and report_reader.attach(text, result, context[:4], lines) == context
                and not report_reader.guard(text, result, context), "report witness")
    _fields(check, *fields)
    if "orientation" not in check:
        require(response.keys() == {"supported", "reason"}, "check response")
    return proof, node, result, context
