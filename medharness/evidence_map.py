"""Read-only shadow map of source evidence and pre-synthesis decisions.

Only event-local references may introduce spans. The planner, literal extracts,
proposed links, citation checks and scope nominations have distinct provenance.
None of these alone establishes clinical correctness or requirement coverage.
"""
from collections import defaultdict
from copy import deepcopy
import re
from types import SimpleNamespace

from . import question_graph, report_identity, result_memory


def _signature(row):
    return row["text"], tuple(row["spans"])


def _source(trace, sid):
    sp = trace["spans"][sid]
    key = sp["key"]
    doc = trace["docs"][key]
    if (sp["id"] != sid or doc["key"] != key or doc.get("pmid") not in (None, key)
            or not sp["text"].strip()):
        raise ValueError(f"Invalid span join {sid}")
    if sp["view"] == "fulltext":
        # A versionless passage ID may have a versioned PubMed accession.
        acc = sid.partition(":")[0]
        pmcid = doc.get("pmcid") or ""
        valid = (re.fullmatch(r"PMC\d+(?:\.\d+)?", acc) and ":" in sid
                 and (acc == pmcid or ("." not in acc and re.fullmatch(re.escape(acc) + r"\.\d+", pmcid))))
    else:
        valid = ((sp["view"] == "title" and sid == key + "#t")
                 or (sp["view"] == "abstract" and re.fullmatch(re.escape(key) + r"#a\d+", sid)))
    if not valid:
        raise ValueError(f"Span belongs to another report {sid}")
    return sp


def _quote(row, sp):
    """Revalidate both the quote and all saved offsets against this trace."""
    raw = dict(line=1, quote=row["quote"], **result_memory.compact(row))
    checked = result_memory.validate([raw], [sp])
    if not checked or any(checked[0][k] != row[k] for k in ("key", "span", "start", "end", "fields")):
        raise ValueError("Stale result memory")
    return row


def build(trace):
    """Project an archived trace or live trace prefix into a JSON-ready map.

    Event numbers are one-based. Only the earliest scope_pool and its prefix are
    considered. In particular the final answer, final evidence and later checks
    never participate. A scope proposal can remain unresolved even with citations.
    """
    reports, spans, windows, checks, requests = {}, {}, [], [], []
    proofs, claim_proofs = defaultdict(list), defaultdict(list)
    reviews, pool, stages = {}, {}, {}
    docs = SimpleNamespace(docs=trace["docs"])

    def observe(sid, key=None):
        sp = _source(trace, sid)
        if key is not None and sp["key"] != key:
            raise ValueError("Cross-report condition or result")
        spans[sid] = sp
        return sp

    end = 0
    planned = []
    for n, event in enumerate(trace["events"], 1):
        stage = event["stage"]
        if stage in ("scope_pick", "scope_merge"):
            break
        end = n
        if stage in ("plan", "scope_review", "scope_pool"):
            stages[stage] = n
        if stage == "plan":
            planned = event["plan"].get("facets", [])
        elif stage == "select":
            for sid in event["spans"]:
                observe(sid)
            windows.append(dict(event=n, spans=event["spans"]))
        elif stage in ("report_links", "question_links"):
            lines = [observe(i) for i in event["sources"]]
            links = question_graph.sanitize(trace["question"], lines, event["links"])
            if links != event["links"]:
                raise ValueError("Invalid request or cross-report question link")
            for link in links:
                requests.append(dict(event=n, request=link["request"],
                                     proposed={k: lines[v-1]["id"] for k, v in link.items() if k != "request"}))
        elif stage in ("result_memory", "report_read", "study_map"):
            key = event["key"]
            paper = reports.setdefault(key, dict(publication=report_identity.publication(docs, key),
                                                 reads=[], quotes=[], proposals=[], role_hints={}))
            source = {sid: observe(sid, key) for sid in event["sources"]}
            paper["reads"].append(dict(event=n, stage=stage, sources=list(source), error=event.get("error")))
            if event.get("error"):
                continue
            if stage == "result_memory":
                for row in event["results"]:
                    paper["quotes"].append(dict(event=n, **_quote(row, source[row["span"]])))
            elif stage == "study_map":
                edges = event["edges"]
                if any(i not in source for ids in edges.values() for i in ids):
                    raise ValueError("Condition outside study map")
                paper["role_hints"] = edges
                paper["role_event"] = n
                for f in event["findings"]:
                    if (not f["result"] or any(i not in source for i in f["result"] + f["context"])
                            or any(source[i]["view"] == "title" for i in f["result"])):
                        raise ValueError("Invalid study proposal")
                    # Source IDs only. A generated sentence is never an evidence field.
                    paper["proposals"].append(dict(event=n, result=f["result"], context=f["context"]))
        elif stage in ("report_check", "study_check"):
            key = event["key"]
            row = event["candidate"]
            result = event["result_ids"]
            context = [i for i in row["spans"] if i not in result]
            read_stage = "report_read" if stage == "report_check" else "study_map"
            reads = reports[key]["reads"]
            if (not result or row["spans"] != result + context or event.get("context_ids", context) != context
                    or not any(r["stage"] == read_stage and not r["error"] and set(row["spans"]) <= set(r["sources"])
                               for r in reads)):
                raise ValueError("Untraceable result or context")
            accepted = event["accepted"]
            if accepted and (event.get("error") or event.get("flags")
                             or event["response"].get("supported") is not True
                             or any(spans[i]["view"] == "title" for i in result)):
                raise ValueError("Inconsistent accepted finding")
            if accepted:
                proofs[_signature(row)].append(n)
            checks.append(dict(event=n, stage=stage, key=key, result=result, context=context,
                               text=row["text"], accepted=accepted))
        elif stage == "claim_decision" and event.get("result"):
            claim_proofs[_signature(event["result"])].append(dict(event=n, id=event["sentence_id"]))
        elif stage == "scope_review":
            reviews = event["response"] if not event.get("error") else {}
        elif stage == "scope_pool":
            pool = event
            break

    for check in checks:
        hints = reports[check["key"]]["role_hints"]
        cited = set(check["result"] + check["context"])
        # Hints on another line of the same report are leads for a future
        # reread. They must never be attached as conditions of this result.
        check["cited_role_hints"] = {k: [i for i in ids if i in cited] for k, ids in hints.items()
                                     if cited.intersection(ids)}
        check["uncited_roles"] = [k for k, ids in hints.items() if ids and not cited.intersection(ids)]

    candidates = {}
    for cid, row in pool.get("candidates", {}).items():
        for sid in row["spans"]:
            observe(sid)
        sig = _signature(row)
        candidates[cid] = dict(text=row["text"], spans=row["spans"], eligible=cid in pool["eligible"],
                               report_checks=proofs[sig], claim_decisions=claim_proofs[sig])
    parts = []
    # clean_facets drops unlinked requests. Recover these from the raw review.
    for f in reviews.get("facets", pool.get("facets", [])):
        ids = [i for i in dict.fromkeys(f["ids"]) if i in candidates and candidates[i]["eligible"]]
        structured = [i for i in ids if candidates[i]["report_checks"]]
        parts.append(dict(part=f["part"], nominated=ids, with_report_checks=structured,
                          state="proposed" if ids else "unresolved"))
    return deepcopy(dict(qid=trace["qid"], question=trace["question"], end_event=end, stages=stages,
                         planned=planned, windows=windows, spans=spans, reports=reports, question_links=requests,
                         checks=checks, candidates=candidates, parts=parts, conflict_status="unassessed"))
