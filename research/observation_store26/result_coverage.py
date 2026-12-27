"""S59. Structural coverage of one ordered Study Map run. No inference or I/O."""

import re


_ROLES = {"identity", "population", "intervention", "comparator", "conditions"}
_BATCH = {"report_read", "report_check", "study_map", "study_pick", "study_check", "study_repair"}
_SUFFIX = ("scope_selection", "scope_review", "scope_pool", "scope_pick", "scope_revision",
           "scope_appeal", "scope_merge", "full_writer")
_STAGES = _BATCH.union(_SUFFIX, {"result_memory"})


class _Invalid(ValueError):
    pass


def _require(ok, code):
    if not ok:
        raise _Invalid(code)


def _id(value):
    _require(type(value) is str and re.fullmatch(r"[A-Za-z0-9_#.:/-]+", value), "invalid_id")
    return value


def _list(value, code):
    _require(type(value) is list, code)
    return value


def _ids(value, code, *, nonempty=False):
    ids = [_id(s) for s in _list(value, code)]
    _require((ids or not nonempty) and len(ids) == len(set(ids)), code)
    return ids


def _bit(event, field):
    value = event.get(field)
    _require(type(value) is bool, "invalid_" + field)
    return value


def _error(event):
    error = event.get("error")
    _require(error is None or type(error) in (str, bool), "invalid_error")
    return bool(error)


def _same(a, b):
    return a["spans"] == b["spans"] and (
        "text" not in a or "text" not in b or a["text"] == b["text"])


def _label(row):
    if "text" in row:
        _require(type(row["text"]) is str and row["text"].strip(), "invalid_row_text")
        return row["text"]


class _Run:
    def __init__(self):
        self.n = 0
        self.reports, self.lines, self.findings, self.checks = {}, {}, {}, {}
        self.options, self.picks, self.repairs, self.paths = {}, {}, {}, {}
        self.stages, self.errors, self.missing = {}, [], []
        self.out = dict(ok=True, stages=self.stages, errors=self.errors, missing=self.missing,
                        reports=self.reports, addresses=self.lines, findings=self.findings,
                        options=self.options, picks=self.picks, checks=self.checks,
                        repairs=self.repairs, paths=self.paths)
        self.accepted = {}  # ordered complete path -> check event numbers
        self.labels = {}  # optional equality tokens, never part of the output

    def path(self, ids, key=None):
        ids = _ids(ids, "invalid_path", nonempty=True)
        for sid in ids:
            _require(sid in self.spans, "unknown_span")
            if key is not None:
                _require(self.spans[sid]["key"] == key, "cross_report")
        return ids

    def result(self, ids, sources, allow_title=False):
        result = _ids(ids, "invalid_result", nonempty=True)
        _require(set(result) <= set(sources), "result_outside_window")
        _require(allow_title or all(self.spans[i]["view"] != "title" for i in result),
                 "title_result")
        for sid in result:
            self.lines.setdefault(sid, dict(key=self.spans[sid]["key"], memory=[], mapped=[],
                                            reported=[], P=[], U=[], suppressed=[], checks=[],
                                            report_accepted=[], study_accepted=[], occurs={},
                                            as_result={}))
        return result

    def memory(self, event):
        key = _id(event.get("key"))
        sources = self.path(event.get("sources"), key)
        rows = _list(event.get("results"), "missing_results")
        for row in rows:
            _require(row.get("key", key) == key, "memory_key")
            sid = _id(row.get("span"))
            _require(sid in sources, "memory_window")
            if not _error(event):
                self.result([sid], sources)
                self.lines[sid]["memory"].append(self.n)
        self.out.setdefault("memory", {})[str(self.n)] = dict(key=key, sources=sources)

    def node(self, event, report):
        sources = report["sources"]
        _require(event.get("sources") == sources, "map_window")
        report.update(map=self.n, findings=[], roles_logged="edges" in event)
        if "edges" in event:
            edges = event["edges"]
            _require(type(edges) is dict and edges.keys() <= _ROLES, "invalid_roles")
            report["edges"] = {role: _ids(edges[role], "invalid_role") for role in sorted(edges)}
            _require(all(set(ids) <= set(sources) for ids in edges.values()), "role_window")
        rows = _list(event.get("findings"), "missing_findings")
        _require(not rows or not _error(event), "failed_map_findings")
        for j, row in enumerate(rows, 1):
            result = self.result(row.get("result"), sources)
            context = _ids(row.get("context"), "invalid_context")
            _require(set(context) <= set(sources) - set(result), "map_context")
            fid = f"M{self.n}R{j}"
            self.findings[fid] = dict(result=result, context=context, key=event["key"])
            self.labels[fid] = _label(row)
            if "bindings" in row:
                bindings = row["bindings"]
                _require(type(bindings) is dict and bindings.keys() <= _ROLES, "invalid_bindings")
                linked = set(result + context)
                for role, ids in bindings.items():
                    _require(set(_ids(ids, "invalid_binding")) <= linked, "binding_path")
                if "edges" in report:
                    _require(bindings == {k: [s for s in ids if s in linked]
                                          for k, ids in report["edges"].items() if linked.intersection(ids)},
                             "binding_drift")
                self.findings[fid]["bindings"] = {k: v.copy() for k, v in bindings.items()}
            report["findings"].append(fid)
            for sid in result:
                self.lines[sid]["mapped"].append(fid)

    def offer(self, kind, nodes):
        """Freeze the represented set before ANY U check, including fresh reader votes."""
        offers = {}
        if kind == "U":
            self.out["new_reports"] = nodes.copy()
            self.out["represented"] = list(dict.fromkeys(c["key"] for c in self.checks.values()
                                                         if c["accepted"]))
        for i, key in enumerate(nodes, int(kind == "P")):
            report = self.reports.setdefault(key, {})
            if kind == "U":
                before = [int(n) for n, c in self.checks.items()
                          if c["key"] == key and c["accepted"]]
                report.update(slot=i, accepted_before_u=before, suppressed=bool(report.get("prior") and before))
                if "map" not in report:
                    continue
                if report["suppressed"]:
                    for fid in report["findings"]:
                        for sid in self.findings[fid]["result"]:
                            self.lines[sid]["suppressed"].append(fid)
                    continue
            for j, fid in enumerate(report["findings"], int(kind == "P")):
                cid = f"{kind}{i}R{j}"
                offers[cid] = dict(finding=fid)
                for sid in self.findings[fid]["result"]:
                    self.lines[sid][kind].append(cid)
        self.options.update(offers)
        return offers

    def check(self, event, report, *, study):
        key = event["key"]
        accepted = _bit(event, "accepted")
        _require(study or not {"candidate_id", "repair"}.intersection(event), "report_alias")
        _require(not accepted or not (_error(event) or event.get("flags")), "inconsistent_accept")
        result = self.result(event.get("result_ids"), report["sources"], not study and not accepted)
        path = self.path(event["candidate"].get("spans"), key)
        label = _label(event["candidate"])
        context = path[len(result):]
        _require(path[:len(result)] == result and set(context) <= set(report["sources"])
                 and event.get("context_ids", context) == context, "check_path")
        check = dict(key=key, result=result, context=context, accepted=accepted, error=_error(event))
        if "flags" in event:
            check["flagged"] = bool(_list(event["flags"], "invalid_flags"))
        if study:
            cid = _id(event.get("candidate_id"))
            repair = _bit(event, "repair")
            check.update(candidate_id=cid, repair=repair)
            if repair:
                original = self.parent(cid, key)
                _require(set(result) <= set(original["result"]), "repair_result")
                attempt = self.repairs.setdefault(cid, {})
                _require(attempt.get("submitted", True) and "check" not in attempt, "repair_order")
                attempt["check"] = self.n
            else:
                option = self.options[cid]
                finding = self.findings[option["finding"]]
                original = self.labels[option["finding"]]
                _require(original is None or label is None or label == original, "alias_text")
                _require(key == finding["key"] and result == finding["result"], "alias_result")
                _require(context[:len(finding["context"])] == finding["context"], "alias_context")
                option["first"] = self.n
        if accepted:
            self.accepted.setdefault(tuple(path), []).append(self.n)
        self.checks[str(self.n)] = check
        for sid in result:
            line = self.lines[sid]
            line["checks"].append(self.n)
            if not study:
                line["reported"].append(self.n)
            if accepted:
                line["study_accepted" if study else "report_accepted"].append(self.n)

    def parent(self, cid, key):
        # correct() assigns L using the zero-based index in the unfiltered history.
        if re.fullmatch(r"L(0|[1-9][0-9]{0,8})", cid):
            n = int(cid[1:]) + 1
            _require("candidate_id" not in self.checks.get(str(n), {}), "repair_parent")
        else:
            n = self.options.get(cid, {}).get("first")
        parent = self.checks.get(str(n))
        _require(parent and parent["key"] == key and not parent["accepted"]
                 and n not in self.errors, "repair_parent")
        return parent

    def batch(self, kind, numbers, papers=None):
        reads, nodes, pending = [], [], []
        offered = None
        correcting = False
        for self.n in numbers:
            event = self.events[self.n - 1]
            stage = event["stage"]
            if stage == "study_pick":
                _require(kind == "P" or papers is not None, "missing_u_slate")
                _require(offered is None and not correcting and reads == nodes, "pick_layout")
                offered = self.offer(kind, nodes if kind == "P" else papers)
                pending = _ids(event.get("selected"), "invalid_selection")
                _require(offered and set(pending) <= offered.keys(), "unknown_selection")
                _require(not pending or not _error(event), "failed_selection")
                self.picks[kind] = dict(event=self.n, selected=pending.copy())
                if not _error(event):
                    for cid in offered:
                        offered[cid]["selected"] = cid in pending
                continue

            key = _id(event.get("key"))
            report = self.reports.get(key)
            if stage in ("report_read", "report_check", "study_map"):
                _require(offered is None and not correcting, "read_after_pick")
                if stage == "report_read":
                    _require(not nodes and report is None, "read_layout")
                    reads.append(key)
                    self.reports[key] = dict(read=self.n, prior=kind == "P",
                                             sources=self.path(event.get("sources"), key))
                elif stage == "report_check":
                    _require(not nodes and reads and reads[-1] == key
                             and report["read"] not in self.errors, "report_check_order")
                    self.check(event, report, study=False)
                else:
                    _require(len(nodes) < len(reads) and reads[len(nodes)] == key, "map_order")
                    nodes.append(key)
                    self.node(event, report)
                continue

            cid = _id(event.get("candidate_id"))
            _require(report and "map" in report, "missing_check_map")
            if stage == "study_repair" or _bit(event, "repair"):
                _require(kind == "P" and not pending, "repair_order")
                correcting = True
                if stage == "study_repair":
                    self.parent(cid, key)
                    submitted = _bit(event, "submitted")
                    _require(cid not in self.repairs and not (submitted and _error(event)), "repair_order")
                    self.repairs[cid] = dict(event=self.n, submitted=submitted)
                    continue
            else:
                _require(pending and pending.pop(0) == cid, "check_selection_order")
            self.check(event, report, study=True)

        if kind == "U" and papers is not None:
            _require(reads == [k for k in papers if k in reads], "late_read_order")
        if reads != nodes:
            self.missing.append("study_map")
            _require(not self.stages.get("scope_pool"), "missing_map_before_pool")
        if offered is None and reads == nodes and (kind == "P" or papers is not None):
            offered = self.offer(kind, nodes if kind == "P" else papers)
            if offered:
                self.missing.append(kind + "_pick")
        if pending or any(a.get("submitted") and "check" not in a for a in self.repairs.values()):
            _require(not self.stages.get("scope_pool"), "missing_check_before_pool")
            self.missing.append("study_check")

    def rows(self, name, rows):
        """Index occurrences independently of accepted, same-row role witnesses."""
        saved = self.paths[name] = {}
        for pos, row in rows:
            path = self.path(row.get("spans"))
            label = _label(row)
            hits = self.accepted.get(tuple(path), [])
            exact = [n for n in hits if label is not None and
                     self.events[n-1]["candidate"].get("text") == label]
            splits = {len(self.checks[str(n)]["result"]) for n in exact}
            saved[str(pos)] = dict(spans=path, path_checks=hits.copy(), row_checks=exact,
                                   roles_known=len(splits) == 1)
            if len(splits) == 1:
                size, = splits
                saved[str(pos)].update(result=path[:size], context=path[size:])
            for sid in path:
                if sid in self.lines:
                    line = self.lines[sid]
                    line["occurs"].setdefault(name, []).append(pos)
                    if sid in saved[str(pos)].get("result", ()):
                        line["as_result"].setdefault(name, []).append(pos)

    def suffix(self, pool, merge, writer):
        if pool is not None:
            self.n = self.stages["scope_pool"][0]
            candidates = pool.get("candidates")
            _require(type(candidates) is dict and all(re.fullmatch(r"C[1-9][0-9]*", _id(c))
                                                      for c in candidates), "invalid_candidates")
            eligible = _ids(pool.get("eligible"), "invalid_eligible")
            _require(set(eligible) <= candidates.keys(), "unknown_eligible")
            self.out["eligible"] = eligible
            self.rows("pool", candidates.items())
            self.rows("eligible", ((c, candidates[c]) for c in eligible))
        if merge is not None:
            self.n = self.stages["scope_merge"][0]
            _require(pool is not None, "merge_without_pool")
            fallback = self.out["scope_fallback"] = _bit(merge, "fallback")
            selected = self.out["selected"] = _ids(merge.get("selected"), "invalid_selected")
            answer = _list(merge.get("answer"), "missing_answer")
            if fallback:
                _require(not selected, "merge_selection")
            else:
                _require(selected and set(selected) <= set(eligible)
                         and len(answer) in (len(selected), len(selected) + 1)
                         and all(_same(candidates[c], r) for c, r in zip(selected, answer)), "merge_selection")
                if len(answer) > len(selected):
                    union = {s for c in selected for s in candidates[c]["spans"]}
                    _require(len(selected) >= 2 and set(answer[-1]["spans"]) <= union
                             and ("relation" not in merge or _same(merge["relation"], answer[-1])),
                             "merge_relation")
            self.rows("retained", enumerate(answer, 1))
        if writer is None:
            return
        self.n = self.stages["full_writer"][0]
        fallback = self.out["writer_fallback"] = _bit(writer, "fallback")
        original = _list(writer.get("original"), "missing_original")
        candidate = _list(writer.get("candidate"), "missing_candidate")
        admitted = _list(writer.get("admitted"), "missing_admitted")
        self.rows("original", enumerate(original, 1))
        if "first_draft" in writer:
            self.rows("first_draft", enumerate(_list(writer["first_draft"], "invalid_first_draft"), 1))
        else:
            self.missing.append("first_draft")
        self.rows("candidate", enumerate(candidate, 1))
        if not candidate:
            self.missing.append("candidate")
        _require(fallback == (not admitted), "writer_delivery")
        indices = writer.get("final_indices")
        if "final_indices" in writer:
            _require(type(indices) is list and all(type(i) is int and 1 <= i <= len(candidate)
                     for i in indices) and indices == sorted(set(indices)), "invalid_final_indices")
            self.out["final_indices"] = indices.copy()
        if admitted:
            chosen = iter(candidate if indices is None else [candidate[i-1] for i in indices])
            _require((indices is None or len(indices) == len(admitted))
                     and all(any(_same(c, a) for c in chosen) for a in admitted), "admission_path")
        self.rows("delivered", enumerate(original if fallback else admitted, 1))

    def summarize(self):
        # Differences are over observed addresses, never over inferred meanings.
        sequence = ("pool", "eligible", "retained", "original", "first_draft", "candidate", "delivered")
        seen = {name: {sid for sid, line in self.lines.items() if name in line["occurs"]}
                for name in self.paths if name not in self.missing}
        changes = {}
        for left, right in zip(sequence, sequence[1:]):
            if left in seen and right in seen:
                changes[right] = dict(lost=sorted(seen[left] - seen[right]),
                                      added=sorted(seen[right] - seen[left]))
        self.out["changes"] = changes
        self.out["missing"] = list(dict.fromkeys(self.missing))
        self.out["counts"] = dict(addresses=len(self.lines), findings=len(self.findings),
                                  checks=len(self.checks),
                                  accepted=sum(c["accepted"] for c in self.checks.values()),
                                  occurrences={k: len(v) for k, v in seen.items()})
        return self.out

    def run(self, events, spans):
        self.events = _list(events, "invalid_events")
        _require(type(spans) is dict, "invalid_spans")
        self.spans = spans
        for sid, sp in spans.items():
            _require(sp.get("id") == _id(sid) and sp.get("view") in ("title", "abstract", "fulltext"),
                     "invalid_span")
            key = _id(sp.get("key"))
            native = re.fullmatch(r"(.+)#(t|a[0-9]+)", sid)
            if native:
                _require(native[1] == key and sp["view"] == ("title" if native[2] == "t"
                                                            else "abstract"), "span_key")
        batch = []
        suffix = {}
        for self.n, event in enumerate(events, 1):
            stage = _id(event.get("stage"))
            if stage not in _STAGES:
                continue
            self.stages.setdefault(stage, []).append(self.n)
            if _error(event):
                self.errors.append(self.n)
            if stage == "result_memory":
                _require(not (batch or suffix), "memory_order")
                self.memory(event)
            elif stage in _BATCH:
                _require(not suffix.keys() - {"scope_selection"}, "late_batch")
                batch.append(self.n)
            else:
                _require(not suffix or _SUFFIX.index(stage) > _SUFFIX.index(next(reversed(suffix))),
                         "suffix_order")
                suffix[stage] = event
        for name in ("result_memory", "report_read", "study_map", "scope_selection",
                     "scope_pool", "scope_merge", "full_writer"):
            if name not in self.stages:
                self.missing.append(name)

        pool = suffix.get("scope_pool")
        selection = suffix.get("scope_selection")
        papers = None
        if pool is not None:
            self.n = self.stages["scope_pool"][0]
            papers = _ids(pool.get("new_reports"), "invalid_new_reports")
        if selection is not None:
            self.n = boundary = self.stages["scope_selection"][0]
            slate = _ids(selection.get("papers"), "invalid_papers")
            _require(papers is None or papers == slate, "slate_mismatch")
        else:
            # With the marker stripped, the first P pick closes the initial map
            # window. A later read or second pick starts the new batch.
            picks = self.stages.get("study_pick", [])
            first = picks[0] if picks else len(events) + 1
            boundary = next((n for n in batch if n > first and
                             events[n-1]["stage"] in ("report_read", "study_pick")), len(events)+1)
        early = [n for n in batch if n < boundary]
        late = [n for n in batch if n >= boundary]
        self.batch("P", early)
        if papers is not None or late:
            self.batch("U", late, papers)
        self.suffix(pool, suffix.get("scope_merge"), suffix.get("full_writer"))
        return self.summarize()


def project(events, spans):
    """Return detached JSON data or a closed failure with a 1-based event (0 for input)."""
    run = _Run()
    try:
        return run.run(events, spans)
    except _Invalid as exc:
        return dict(ok=False, code=str(exc), event=run.n)
    except (KeyError, AttributeError, IndexError, TypeError, RecursionError):
        return dict(ok=False, code="malformed_event" if run.n else "malformed_input", event=run.n)
