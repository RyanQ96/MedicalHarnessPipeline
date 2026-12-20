"""Replay one bounded abstract recovery step with alternative gaps and no model calls.

Only the initial selection and the recorded first read enter this simulation.
The output measures which source lines are reachable before any further checks.
"""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from medharness import evidence_first as ef
from medharness.pipeline import Harness, stems
from scripts.ef3_run import CASES, checkpoint
from scripts.ef4c_time import probe


def initial_read(s, events, observations=None):
    """Rebuild gap_rows from recorded nominations and checks in their original order."""
    if s.answer or [e["stage"] for e in s.events] != ["plan", "retrieve", "select"]:
        raise ValueError("Expected a pre-answer checkpoint")
    if events[:3] != s.events:
        raise ValueError("First selection changed")
    labels = list(dict.fromkeys(s.plan["facets"])) or [s.question]
    requested = dict(enumerate(labels, 1))
    groups = {}
    for sid in s.evidence:
        sp = s.spans[sid]
        if sp["view"] != "title":
            groups.setdefault(sp["key"], []).append(sid)
    cursor = 3

    def take(stages, lines, req=None):
        nonlocal cursor
        record = events[cursor] if cursor < len(events) else {}
        if record.get("stage") not in stages or record.get("sources") != lines:
            raise ValueError(f"Unexpected first-read event at index {cursor}")
        if req is not None and record.get("requests") != req:
            raise ValueError("Changed request IDs")
        cursor += 1
        return record

    candidates = []
    for key, lines in groups.items():
        event = take(("evidence_ids", "pool_abstention"), lines)
        if event["stage"] == "pool_abstention":
            if event.get("key") != key:
                raise ValueError("Wrong excluded report")
            continue
        if event["requested"] != list(requested):
            raise ValueError("Changed first-read requirements")
        source = dict(enumerate(lines, 1))
        for row in event["response"].get("rows", []):
            pair = ef.parse(s, source, row, requested)
            if pair and pair not in candidates:
                candidates.append(pair)

    accepted, reasons = {}, {}
    for ids, req in candidates:
        bind = take(("bind_finding",), ids, req)
        reply = bind["response"]
        reason = "unbound"
        if (not bind["error"] and reply.get("bound") is True
                and ef._valid([reply.get(k) for k in ef.ROLES], set(range(len(ids) + 1)))):
            scope = take(("finding_scope",), ids, req)
            decision = scope["response"]
            valid = decision.get("relevant")
            reason = "mismatch" if decision.get("mismatch") is True else "unresolved"
            if (not scope["error"] and decision.get("mismatch") is False
                    and valid and ef._valid(valid, req)):
                reason = "linked"
                # inspect keeps the first context for a result and merges identical pairs.
                row = accepted.setdefault(ids[0], dict(context=ids[1:], requirements=[]))
                if row["context"] == ids[1:]:
                    for i in valid:
                        if requested[i] not in row["requirements"]:
                            row["requirements"].append(requested[i])
        for i in req:
            reasons.setdefault(i, []).append((reason, s.spans[ids[0]]["key"]))
    if cursor < len(events) and events[cursor]["stage"] in (
            "evidence_ids", "pool_abstention", "bind_finding", "finding_scope"):
        raise ValueError("Unexpected extra record in first read")
    findings = {f"V{i}": row for i, row in enumerate(accepted.values(), 1)}
    if observations is not None:
        observations.update({f"V{i}": sid for i, sid in enumerate(accepted, 1)})
    return ef.gap_rows(labels, findings, reasons), reasons


def abstract_ids(s, keys):
    ids = []
    for key in keys:
        spans = Harness.spans_of(None, dict(s.docs[key], passages={}))
        ids.extend([sp["id"] for sp in spans if sp["view"] == "abstract"][:14])
    return ids


def replay(s, events):
    anchors = {}
    initial, reasons = initial_read(s, events, anchors)
    timed = probe(initial, {vid: s.spans[sid]["text"] for vid, sid in anchors.items()})
    pool = s.events[2]["pool"]
    window = list(dict.fromkeys(s.spans[sid]["key"] for sid in s.evidence))
    external = [k for k in pool if k not in window]
    linked = [i for i, gap in enumerate(initial, 1) if gap["ids"]]
    cases = [("observed", []), *((f"reopen_{i}", [i]) for i in linked), ("reopen_all", linked)]
    if timed:
        cases.append(("time_probe", [r["facet"] for r in timed if r["status"] == "different time printed"]))
    scenarios = []
    for name, reopened in cases:
        gaps = deepcopy(initial)
        for i in reopened:
            gaps[i-1]["ids"] = []
        pending = [i for i, gap in enumerate(gaps, 1) if not gap["ids"]]
        # The priority boost in recover applies only to initially read documents.
        # All external ties preserve the original pool order.
        words = set(stems(" ".join(gaps[i-1]["requirement"] for i in pending)))

        def overlap(key):
            doc = s.docs[key]
            terms = set(stems(doc.get("title", "") + " " + doc.get("abstract", "")))
            return len(words & terms) / max(1, len(terms)) ** 0.5

        ranking = sorted(external, key=overlap, reverse=True)
        sources, seen, new, old, original = [], [], [], [], []
        if pending:
            sources, seen, new = ef.recover(deepcopy(s), pool, gaps, reasons)
            if ranking[:2] != new or sources != abstract_ids(s, seen + new):
                raise ValueError("Recovery order or passage budget changed")
            old = external[:2]
            original = abstract_ids(s, seen + old)
        scenarios.append(dict(name=name, reopened=reopened, open=pending, triggered=bool(pending),
                              ranking=ranking, reread=seen, reranked=new, sources=sources,
                              old_top2=old, old_sources=original))
    return dict(question=s.question, initial=initial, reasons=reasons, anchors=anchors, time_audit=timed, pool=pool, window=window,
                initial_sources=list(s.evidence), external=external, scenarios=scenarios)


def load(qid):
    root = Path("data/ef3b")
    name = root / "run/L/traces" / f"{qid}.json"
    hashes = {path: code for code, path in (line.split() for line in
              (root / "outputs.sha256").read_text().splitlines())}
    raw = name.read_bytes()
    if sha256(raw).hexdigest() != hashes[str(name)]:
        raise ValueError("Changed EF3B input")
    trace = json.loads(raw)
    s = checkpoint(qid)
    if trace["qid"] != qid or trace["question"] != s.question:
        raise ValueError("Changed question")
    return replay(s, trace["events"])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    path = parser.parse_args().out
    panel = {qid: load(qid) for qid in CASES}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as output:
        json.dump(panel, output, indent=2, ensure_ascii=False)
        output.write("\n")


if __name__ == "__main__":
    main()
