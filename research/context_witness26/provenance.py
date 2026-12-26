"""Read only the six Writer fields and the upstream atomic evidence prefix."""
from types import SimpleNamespace

from medharness import _writer_contract as protocol
from medharness import full_writer, report_reader, study_binding, study_direction
from medharness.pipeline import Harness


INVALID = (ValueError, TypeError, LookupError, AttributeError, ArithmeticError, RecursionError)


class Refusal(ValueError):
    """Static, text-free structural diagnosis safe to include in the audit."""


def require(ok, reason):
    if not ok:
        raise Refusal(reason)


def only(items, reason):
    require(len(items) == 1, reason)
    return next(iter(items))


def _row(row):
    require(type(row) is dict and row.keys() == {"text", "spans"}, "row")
    text, path = row["text"], row["spans"]
    require(type(text) is str and text.strip() and len(text) <= 4096, "text")
    require(type(path) is list and 1 <= len(path) <= 32
            and all(type(i) is str and 0 < len(i) <= 160 for i in path)
            and len(set(path)) == len(path), "path")


def _originals(state, original):
    """Re-split the stored articles at their actual addresses, including excluded rows."""
    require(type(original) is list and 1 <= len(original) <= 64, "original")
    by_key = {}
    for row in original:
        _row(row)
        for sid in row["spans"]:
            by_key.setdefault(state.spans[sid]["key"], set()).add(sid)
    for key, ids in by_key.items():
        doc = state.docs[key]
        require(type(key) is str and key and doc["pmid"] == doc["key"] == key
                and type(doc["title"]) is str and len(doc["title"]) <= 4096
                and (doc["year"] is None or type(doc["year"]) is int)
                and len(doc.get("abstract") or "") <= 65536, "record")
        pieces = {i.rsplit(".s", 1)[0] for i in ids if state.spans[i]["view"] == "fulltext"}
        passages = {pid: doc["passages"][pid] for pid in pieces}
        lines = Harness.spans_of(None, dict(doc, passages=passages))
        actual = {sp["id"]: sp for sp in lines if sp["id"] in ids}
        require(len(actual) == len(ids) and all(actual[i] == state.spans[i] for i in ids),
                "stale source")


def project(state, summary):
    """Never substitute the delivered State.answer, even when Writer fell back."""
    original = summary["original"]
    _originals(state, original)
    view = SimpleNamespace(docs=state.docs, spans=state.spans, answer=original, question=None)
    payload, aliases, excluded = full_writer.project(view)
    require(summary["aliases"] == aliases and type(summary["aliases"]) is dict
            and type(summary["excluded_positions"]) is list
            and all(type(i) is int for i in summary["excluded_positions"])
            and summary["excluded_positions"] == excluded, "projection")
    rows, uses, flags = (summary[k] for k in ("candidate", "uses", "flags"))
    require(all(type(v) is list for v in (rows, uses, flags))
            and 1 <= len(rows) == len(uses) == len(flags) <= 10, "W2")
    draft = []
    for row, ids in zip(rows, uses):
        _row(row)
        require(type(ids) is list and all(type(i) is str for i in ids), "uses")
        draft.append(dict(text=row["text"], uses=ids))
    expanded = full_writer.expand(payload, dict(sentences=draft))
    for row, item, saved in zip(rows, expanded, flags):
        require(row["spans"] == [aliases[i] for i in item["source_ids"]], "citations")
        require(saved == protocol.issues(item, payload["sources"]), "flags")
    positions = [i for i in range(1, len(original) + 1) if i not in excluded]
    cards = {c["id"]: dict(position=n, row=original[n-1])
             for c, n in zip(payload["cards"], positions, strict=True)}
    require(len({(c["row"]["text"], tuple(c["row"]["spans"])) for c in cards.values()})
            == len(cards), "duplicate card")
    return cards, expanded, payload["sources"], {v: k for k, v in aliases.items()}


def _window(state, key, read, node):
    """Reproduce report_reader.read and replay graph construction, including bindings."""
    lines, left = [], 7200
    for sp in Harness.spans_of(None, dict(state.docs[key], passages={})):
        if not sp["text"] or len(sp["text"]) > min(left, 1600):
            continue
        require(state.spans[sp["id"]] == sp, "window drift")
        lines.append(sp)
        left -= len(sp["text"])
    indices = {sp["id"]: i for i, sp in enumerate(lines, 1)}
    require(read["error"] is None and node["error"] is None
            and read["sources"] == node["sources"] == list(indices), "source window")
    edges = node["edges"]
    require(type(node["findings"]) is list and len(node["findings"]) <= 7, "findings")
    fields = {role: indices[ids[0]] for role, ids in edges.items()}
    fields["name"] = node["name"]
    fields["findings"] = [
        dict(text=f["text"], result=[indices[i] for i in f["result"]],
             context=[indices[i] for i in f["context"]]) for f in node["findings"]
    ]
    expected = study_binding.graph(lines, fields)
    require(expected["name"] and all(node[k] == v for k, v in expected.items()), "graph")


class Evidence:
    """Only pointers in checked original cards can leave this object."""

    def __init__(self, state):
        self.state = state
        self.reads, self.maps, self.checks, self.picks = [], [], [], []
        self.pool = None
        stages = dict(report_read=self.reads, study_map=self.maps,
                      report_check=self.checks, study_check=self.checks, study_pick=self.picks)
        for n, event in enumerate(state.events, 1):
            require(n <= 16384, "event limit")
            stage = event["stage"]
            if stage == "scope_pool":
                self.pool = event
                break
            if stage in ("scope_pick", "scope_merge") or stage.startswith("full_writer"):
                break
            if stage in stages:
                stages[stage].append((n, event))

    def report(self, key):
        r, read = only([(n, e) for n, e in self.reads if e["key"] == key], "read count")
        m, node = only([(n, e) for n, e in self.maps if e["key"] == key], "map count")
        require(r < m, "read order")
        _window(self.state, key, read, node)
        return r, m, node

    def _study(self, n, event, map_number, node, result, context):
        """Require the original map finding at its actual P or scope U address."""
        cid, row = event["candidate_id"], event["candidate"]
        require(event["repair"] is False and
                sum(e.get("candidate_id") == cid for _, e in self.checks) == 1, "check lineage")
        if cid.startswith("P"):
            prefix = "P" + str([e["key"] for _, e in self.maps].index(node["key"]) + 1)
        else:
            papers = self.pool["new_reports"]
            require(papers.count(node["key"]) == 1, "scope address")
            prefix = "U" + str(papers.index(node["key"]))
        if self.picks:
            k, pick = [(k, p) for k, p in self.picks if k < n][-1]
            require(map_number < k < n
                    and pick["error"] is None and type(pick["selected"]) is list
                    and pick["selected"].count(cid) == 1, "selection")
        finding = only([f for j, f in enumerate(node["findings"], 1) if cid == f"{prefix}R{j}"],
                       "finding address")
        a, b, flags = study_binding.witness(node, finding, self.state.spans)
        require(row["text"] == finding["text"] and a == result and b == context and not flags,
                "study witness")
        if "orientation" in event or "source_id" in event["response"] or "orientation_span" in event:
            payload, _ = study_direction.prepare(
                {"study_binding": {"question_conditioned": True, "direction_selection": True}},
                row["text"], result, context)
            require(payload and event["orientation"] == "match" and
                    study_direction.validate(payload, event["response"], row["text"], result, context)
                    == "match", "orientation")
            line = payload["source_options"][event["response"]["source_id"]]["line"]
            require(event["orientation_span"] == result[line-1]["id"], "orientation address")

    def card(self, uid, card, report):
        r, m, node = report
        row, key = card["row"], node["key"]
        path = row["spans"]
        require(set(path) <= set(node["sources"]), "not in window")
        matches = [(n, e) for n, e in self.checks if e["candidate"] == row]
        require(1 <= len(matches) <= 4, "missing or excessive checks")
        splits, proofs = set(), []
        for n, e in matches:
            ids = e["result_ids"]
            require(e["key"] == key and e["accepted"] is True and e["error"] is None
                    and e["flags"] == [] and e["response"]["supported"] is True
                    and type(e["response"]["reason"]) is str
                    and all(e.get(k, True) is True for k in ("attribution_supported", "qualifiers_supported"))
                    and type(ids) is list and 1 <= len(ids) <= 4 and path[:len(ids)] == ids,
                    "invalid check")
            tail = path[len(ids):]
            require(e.get("context_ids", tail) == tail and len(tail) <= 6, "context")
            result = [self.state.spans[i] for i in ids]
            context = [self.state.spans[i] for i in tail]
            if e["stage"] == "report_check":
                require(r < n < m and e["context_ids"] == tail and "candidate_id" not in e
                        and "repair" not in e and "orientation" not in e and
                        not report_reader.guard(row["text"], result, context), "report witness")
            else:
                require(m < n, "map order")
                self._study(n, e, m, node, result, context)
            splits.add(len(ids))
            proofs.append(dict(event=n, stage=e["stage"], candidate_id=e.get("candidate_id")))
        split = only(splits, "inconsistent check roles")
        return dict(card=uid, original_position=card["position"], report=key,
                    read_event=r, map_event=m, checks=proofs, result=path[:split],
                    context=path[split:])
