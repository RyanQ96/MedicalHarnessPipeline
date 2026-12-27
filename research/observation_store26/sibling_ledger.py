"""Offline Study Map observation and address joins before the first scope review."""

import re
from collections import defaultdict
from hashlib import sha256
from typing import NamedTuple

from medharness import study_binding

from .result_coverage import _Invalid, _bit, _error, _id, _ids, _list, _require


_FIELDS = {
    "study_map": {"stage", "key", "sources", "error", "name", "edges", "registrations", "findings"},
    "study_check": {"stage", "key", "candidate_id", "candidate", "result_ids", "flags",
                    "error", "accepted", "repair"},
    "report_check": {"stage", "key", "candidate", "result_ids", "context_ids", "flags",
                     "error", "accepted"},
}
_CID = re.compile(r"P([1-9][0-9]*)R([1-9][0-9]*)|U(0|[1-9][0-9]*)R(0|[1-9][0-9]*)")
_NUMBER = re.compile(
    r"(?<![\w.·+−-])(?P<sign>[+−-]?)(?P<value>[0-9]+(?:[.·][0-9]+)?|[.·][0-9]+)"
    r"(?!\w|[.·][0-9])(?P<percent>\s*%)?"
)


def _numbers(text):
    for m in _NUMBER.finditer(text):
        whole, _, part = m["value"].replace("·", ".").partition(".")
        value = (whole.lstrip("0") or "0") + ("." + part.rstrip("0")).rstrip(".")
        token = m["sign"].replace("−", "-") + value + ("%" if m["percent"] else "")
        yield token, list(m.span())


def _occurrences(text, line):
    source = defaultdict(list)
    for token, offsets in _numbers(line):
        source[token].append(offsets)
    return [dict(value=token, proposal_offsets=offsets, source_offsets=source[token],
                 repeated=len(source[token]) > 1) for token, offsets in _numbers(text)]


def _validate_text(text):
    _require(type(text) is str and text.strip(), "invalid_text")


def _hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


class _Proposal(NamedTuple):
    key: str
    text: str
    result: tuple
    context: tuple

    @property
    def surface(self):
        return self.text, self.result + self.context

    def record(self):
        return dict(key=self.key, text_sha256=_hash(self.text),
                    result_ids=list(self.result), context_ids=list(self.context))


def _candidate(row, spans):
    _require(type(row) is dict and row.keys() == {"text", "spans"}, "invalid_candidate")
    _validate_text(row["text"])
    path = _ids(row["spans"], "invalid_path", nonempty=True)
    _require(all(i in spans for i in path), "unknown_span")
    return row["text"], tuple(path)


class _Ledger:
    def __init__(self, spans):
        self.spans = spans
        self.maps = {}  # key -> event index, in encounter order
        self.windows = {}
        self.graph = {}  # (key, zero-based finding index) -> resolved proposal
        self.checks = {}
        self.proposals = {}
        self.selected = {}  # proposal -> original check indices
        self.parents = {}
        self.repaired = set()
        self.accepted = defaultdict(list)
        self.raw = defaultdict(list)
        self.candidates = {}

    def map(self, n, event):
        key = event["key"]
        _require(key not in self.maps, "duplicate_map")
        self.maps[key] = n
        sources = set(_ids(event["sources"], "invalid_sources", nonempty=True))
        _require(all(self.spans[i]["key"] == key for i in sources), "mixed_sources")
        self.windows[key] = sources
        edges, name = event["edges"], event["name"]
        _require(type(edges) is dict and edges.keys() <= {"identity", *study_binding._ROLES}
                 and type(name) is str and bool(name) == ("identity" in edges), "invalid_edges")
        for role, links in edges.items():
            _require(len(_ids(links, "invalid_edge")) == 1 and links[0] in sources, "invalid_edge")
            anchor = self.spans[links[0]]
            if role == "identity":
                _require(name.strip() and name in anchor["text"], "invalid_identity")
            else:
                _require(anchor["view"] != "title", "title_edge")
        registrations = event["registrations"]
        _require(type(registrations) is dict, "invalid_registrations")
        for code, links in registrations.items():
            _id(code)
            _require(_list(links, "invalid_registration") and set(links) <= sources,
                     "invalid_registration")
        rows = _list(event["findings"], "invalid_findings")
        _require(not _error(event) or not rows, "failed_map_findings")
        for j, row in enumerate(rows):
            _require(type(row) is dict and row.keys() <= {"text", "result", "context", "bindings"},
                     "invalid_finding")
            _validate_text(row["text"])
            result = _ids(row["result"], "invalid_result", nonempty=True)
            context = _ids(row["context"], "invalid_context")
            linked = set(result + context)
            _require(linked <= sources and not set(result).intersection(context)
                     and all(self.spans[i]["view"] != "title" for i in result), "invalid_links")
            if "bindings" in row:
                _require(row["bindings"] == {r: ids for r, ids in edges.items() if ids[0] in linked},
                         "binding_drift")
            # Reconstruct the path only. Check outcomes come from the projection.
            results, contexts, _ = study_binding.witness(event, row, self.spans)
            self.graph[key, j] = _Proposal(key, row["text"], tuple(s["id"] for s in results),
                                           tuple(s["id"] for s in contexts))

    def original(self, n, cid, proposal):
        match = _CID.fullmatch(cid)
        _require(match and cid not in self.parents, "invalid_original")
        key = proposal.key
        if cid.startswith("P"):
            _require(int(match[1]) == list(self.maps).index(key) + 1, "wrong_report")
            j = int(match[2]) - 1
        else:
            j = int(match[4])  # U report slot belongs to an unavailable sparse slate.
        _require(self.graph.get((key, j)) == proposal, "finding_mismatch")
        self.parents[cid] = n
        self.selected.setdefault(proposal, []).append(n)
        return j

    def check(self, n, event):
        key = event["key"]
        study = event["stage"] == "study_check"
        text, path = _candidate(event["candidate"], self.spans)
        result = tuple(_ids(event["result_ids"], "invalid_result", nonempty=True))
        context = path[len(result):]
        _require(path[:len(result)] == result and all(self.spans[i]["key"] == key for i in path),
                 "invalid_check_path")
        proposal = _Proposal(key, text, result, context)
        accepted, error = _bit(event, "accepted"), _error(event)
        flags = _list(event["flags"], "invalid_flags")
        _require(all(type(f) is str and f for f in flags), "invalid_flags")
        _require(not accepted or not (error or flags), "inconsistent_accept")
        _require(not (study or accepted) or all(self.spans[i]["view"] != "title" for i in result),
                 "title_result")
        status = "accepted" if accepted else "rejected"
        if error or flags:
            status = "error" if error else "flagged"
        record = dict(proposal.record(), stage=event["stage"], outcome=status, flag_count=len(flags))
        if study:
            cid = _id(event["candidate_id"])
            repair = _bit(event, "repair")
            _require(key in self.maps, "missing_map")
            record.update(candidate_id=cid, repair=repair)
            if repair:
                parent = self.parents.get(cid)
                _require(parent is not None and parent not in self.repaired
                         and self.proposals[parent].key == key
                         and self.checks[parent]["outcome"] in ("flagged", "rejected")
                         and set(result) <= set(self.proposals[parent].result), "invalid_repair")
                self.repaired.add(parent)
                record["parent"] = parent
            else:
                record["finding_index"] = self.original(n, cid, proposal)
        else:
            _require(event["context_ids"] == list(context), "report_context")
            self.parents[f"L{n}"] = n
        self.checks[n] = record
        self.proposals[n] = proposal
        if accepted:
            self.accepted[proposal].append(n)

    def index_candidates(self, candidates):
        _require(type(candidates) is dict, "invalid_candidates")
        for cid in sorted(candidates):
            _require(re.fullmatch(r"C[1-9][0-9]*", _id(cid)), "invalid_candidate_id")
            text, path = _candidate(candidates[cid], self.spans)
            self.raw[text, path].append(cid)
            keys = list(dict.fromkeys(self.spans[i]["key"] for i in path))
            self.candidates[cid] = dict(keys=keys, spans=list(path), text_sha256=_hash(text),
                                        accepted_checks=[])
        for n, proposal in self.proposals.items():
            ids = self.raw.get(proposal.surface, [])
            self.checks[n]["raw_exact_ids"] = ids.copy()
            if self.checks[n]["outcome"] == "accepted":
                for cid in ids:
                    self.candidates[cid]["accepted_checks"].append(n)

    def address(self, sid):
        results, contexts = [], []
        for n, proposal in self.proposals.items():
            if self.checks[n]["outcome"] == "accepted":
                if sid in proposal.result:
                    results.append(n)
                elif sid in proposal.context:
                    contexts.append(n)
        roles = {}
        for cid, row in self.candidates.items():
            if sid not in row["spans"]:
                continue
            uses = {"result" if sid in self.proposals[n].result else "context"
                    for n in row["accepted_checks"]}
            if len(row["keys"]) > 1:
                roles[cid] = "mixed"
            elif len(uses) == 1:
                roles[cid] = uses.pop()
            else:
                roles[cid] = "ambiguous" if uses else "unknown"
        return dict(result_acceptances=results, context_acceptances=contexts, raw_roles=roles)

    def observation(self, proposal, initial):
        indices = sorted({self.checks[n]["finding_index"] for n in initial})
        siblings = []
        for (key, j), other in self.graph.items():
            if key != proposal.key or j in indices:
                continue
            shared = [i for i in proposal.result if i in other.result]
            if shared:
                siblings.append(dict(finding_index=j, shared_result_ids=shared,
                                     initial_checks=[n for n in self.selected.get(other, [])
                                                     if self.checks[n]["finding_index"] == j],
                                     exact_acceptances=self.accepted.get(other, []).copy(),
                                     raw_exact_ids=self.raw.get(other.surface, []).copy()))
        addresses = {sid: self.address(sid) for sid in proposal.result}
        exact = self.accepted.get(proposal, []).copy()
        others = sorted({n for a in addresses.values() for n in a["result_acceptances"]} - set(exact))
        raw = self.raw.get(proposal.surface, []).copy()
        cited = sorted({cid for a in addresses.values() for cid in a["raw_roles"]})
        repairs = [n for n, check in self.checks.items() if check.get("parent") in initial]
        row = dict(proposal.record(), map_event=self.maps[proposal.key], finding_indices=indices,
                   aliases=[self.checks[n]["candidate_id"] for n in initial],
                   initial_checks=initial.copy(), repair_checks=repairs, exact_acceptances=exact,
                   other_result_acceptances=others, raw_exact_ids=raw, raw_citing_ids=cited,
                   addresses=addresses, other_findings=siblings, other_finding_count=len(siblings),
                   acceptance_status="exact" if exact else "other_result_only" if others else "none",
                   raw_status="exact" if raw else "other_citation_only" if cited else "none")
        if len(proposal.result) == 1:
            line = self.spans[proposal.result[0]]["text"]
            row["numbers"] = _occurrences(proposal.text, line)
        return row

    def output(self):
        rows = [self.observation(p, ns) for p, ns in self.selected.items()]
        counts = dict(findings=len(self.graph), checks=len(self.checks), candidates=len(self.candidates),
                      originals=sum(len(ns) for ns in self.selected.values()), observations=len(rows),
                      exact_accepted=sum(bool(r["exact_acceptances"]) for r in rows),
                      other_result_only=sum(r["acceptance_status"] == "other_result_only" for r in rows),
                      cited_without_exact_acceptance=sum(bool(r["raw_citing_ids"]) and
                                                         not r["exact_acceptances"] for r in rows))
        return dict(ok=True, counts=counts, observations=rows, candidates=self.candidates,
                    checks={str(n): row for n, row in self.checks.items()})


def project(events, spans, candidates):
    """Join a projected prefix and raw scope candidates, or return a closed failure."""
    n = None
    try:
        _require(type(spans) is dict, "invalid_spans")
        for sid, sp in spans.items():
            _require(type(sp) is dict and sp["id"] == _id(sid)
                     and sp["view"] in ("title", "abstract", "fulltext"), "invalid_span")
            _id(sp["key"])
            _validate_text(sp["text"])
            native = re.fullmatch(r"(.+)#(t|a[0-9]+)", sid)
            if native:
                view = "title" if native[2] == "t" else "abstract"
                _require((sp["key"], sp["view"]) == (native[1], view), "span_address")
        ledger = _Ledger(spans)
        for n, event in enumerate(_list(events, "invalid_events")):
            _require(type(event) is dict, "invalid_event")
            stage = _id(event["stage"])
            _require(stage not in ("scope_review", "scope_pool", "scope_pick", "scope_revision",
                                   "scope_appeal", "scope_merge", "full_writer"), "outside_prefix")
            if stage not in _FIELDS:
                continue
            _require(event.keys() == _FIELDS[stage], "invalid_fields")
            _id(event["key"])
            if stage == "study_map":
                ledger.map(n, event)
            else:
                ledger.check(n, event)
        # Report checks can precede their maps.
        for n, p in ledger.proposals.items():
            if p.key in ledger.windows:
                _require(set(p.surface[1]) <= ledger.windows[p.key], "outside_sources")
        n = None
        ledger.index_candidates(candidates)
        return ledger.output()
    except _Invalid as exc:
        return dict(ok=False, code=str(exc), event=n)
    except (KeyError, AttributeError, IndexError, TypeError, ValueError, RecursionError, ArithmeticError):
        return dict(ok=False, code="malformed_input", event=n)
