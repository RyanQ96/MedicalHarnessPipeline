"""Check W11 provenance across nested runs and export one traceable graph per question."""
import argparse
from collections import Counter
import json
from pathlib import Path

from medharness import report_reader, study_binding
from scripts.w9_run import questions


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_node(node, spans):
    scope = set(node["sources"])
    require(scope and all(spans[i]["key"] == node["key"] for i in scope), "Mixed report")
    for ids in [*node["edges"].values(), *node["registrations"].values()]:
        require(ids and set(ids) <= scope, "Missing role evidence")
    if node["name"]:
        require(any(node["name"] in spans[i]["text"] for i in node["edges"]["identity"]),
                "Missing identity witness")
    for row in node["findings"]:
        linked = set(row["result"] + row["context"])
        require(row["result"] and linked <= scope, "Invalid finding")
        for role, ids in row["bindings"].items():
            require(ids and set(ids) <= linked & set(node["edges"][role]), "Dangling binding")


def check_repair(event, prior):
    require(not prior["accepted"] and not prior.get("repair") and not prior.get("error")
            and prior["key"] == event["key"], "Ineligible repair")
    if event["stage"] == "study_check":
        require(event["result_ids"] and set(event["result_ids"]) <= set(prior["result_ids"]),
                "Changed outcome span")


def check_transition(before, after):
    start = len(before["events"])
    require(after["events"][:start] == before["events"], "Changed event prefix")
    additions = after["events"][start:]
    choices = list(before["answer"])
    answer = before["answer"]
    for e in additions:
        if e["stage"] in {"report_check", "study_check"} and e["accepted"]:
            choices.append(e["candidate"])
        if e["stage"] == "study_merge":
            require(all(c in choices for c in e["options"].values()), "Unchecked merge input")
            ids = e["selected"]
            require(len(set(ids)) == len(ids), "Duplicate selection")
            if ids:
                answer = [e["options"][i] for i in ids]
            require(e["answer"] == answer, "Rewritten merge output")
    require(after["answer"] == answer, "Untracked answer change")


def audit(t):
    counts = Counter()
    nodes, originals, attempts = {}, {}, {}
    submitted, rechecked = set(), set()
    events = t["events"]
    for i, e in enumerate(events):
        stage = e["stage"]
        if e.get("error"):
            counts["error_" + stage] += 1
        if stage == "study_map":
            check_node(e, t["spans"])
            require(e["key"] not in nodes, "Duplicate report")
            nodes[e["key"]] = e
            counts.update(maps=1, labeled=int(bool(e["name"])), findings=len(e["findings"]))
        elif stage == "report_check":
            originals[f"L{i}"] = e
        elif stage in ("study_repair", "study_check"):
            cid = e["candidate_id"]
            node = nodes[e["key"]]
            if stage == "study_repair":
                require(cid not in attempts, "Repeated repair")
                check_repair(e, originals[cid])
                attempts[cid] = e
                if e["submitted"]:
                    submitted.add(cid)
                continue
            refs = e["candidate"]["spans"]
            require(e["result_ids"] and set(e["result_ids"]) <= set(refs) <= set(node["sources"]),
                    "Unanchored result")
            require(e["accepted"] == (not e["flags"] and not e["error"] and
                                      e["response"].get("supported") is True), "Invalid verdict")
            if e["repair"]:
                require(cid in submitted and cid not in rechecked, "Unexpected repair check")
                check_repair(e, originals[cid])
                rechecked.add(cid)
                if e["accepted"]:
                    counts["repair_accepted"] += 1
                    counts["repair_in_final"] += int(e["candidate"] in t["answer"])
            else:
                require(cid not in originals, "Repeated original")
                originals[cid] = e
                counts.update(graph_checks=1, graph_accepted=int(e["accepted"]))
    require(submitted == rechecked and len(attempts) <= 8, "Repair count mismatch")
    counts.update(attempts=len(attempts), submitted=len(submitted))
    return counts


def example(t):
    nodes = [e for e in t["events"] if e["stage"] == "study_map"]
    if not nodes:
        return None
    checks = [e for e in t["events"] if e["stage"] == "study_check"]

    def rank(n):
        rows = [e for e in checks if e["key"] == n["key"] and e["accepted"]]
        chosen = [e for e in rows if e["candidate"] in t["answer"]]
        return (any(e["repair"] for e in chosen), len(chosen), bool(n["name"]), len(rows))

    node = max(nodes, key=rank)
    key = node["key"]
    lines = {i: t["spans"][i]["text"] for i in node["sources"]}
    edges = [dict(role=k, ids=v) for k, v in node["edges"].items() if v]
    edges.extend(dict(role="Registration " + k, ids=v) for k, v in node["registrations"].items())
    claims = []
    for e in checks:
        if e["key"] != key:
            continue
        row = e["candidate"]
        prefix = "Correction · " if e["repair"] else ""
        verdict = "Rejected" if not e["accepted"] else (
            "Verified and in D" if row in t["answer"] else "Verified")
        claims.append(dict(text=row["text"], status=prefix + verdict, refs=row["spans"]))
        edges.append(dict(role=f"C{len(claims)} result", ids=e["result_ids"]))
    return dict(title=t["docs"][key]["title"] or key, identity=node["name"] or "No unique name recorded",
                lines=lines, edges=edges, claims=claims)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--dashboard", action="store_true")
    args = parser.parse_args()
    root = args.root
    total, rows, graphs = Counter(), {}, {}
    for qid, question in questions(root / "generation/questions.jsonl"):
        previous = None
        for arm in "ABGD":
            trace = json.loads((root / "run" / arm / "traces" / (qid + ".json")).read_text())
            require(trace["qid"] == qid and trace["question"] == question, "Question mismatch")
            require(not trace["verbatim_issues"], "Invalid quote")
            if previous:
                check_transition(previous, trace)
            previous = trace
        rows[qid] = audit(trace)
        total.update(rows[qid])
        graphs[qid] = example(trace)
    (root / "audit.json").write_text(json.dumps(dict(total=total, rows=rows), indent=2) + "\n")
    print(dict(total))
    if args.dashboard:
        page = json.loads((root / "w11.json").read_text())
        page["notes"] = json.loads((root / "notes.json").read_text())
        for name, prompt in [
            ("Question-directed report reader", report_reader._READ),
            ("Single-report check", report_reader._CHECK),
            ("Document-only graph extraction", study_binding._MAP),
            ("Graph selection", study_binding._PICK),
            ("Graph verification", study_binding._VERIFY),
            ("One correction", study_binding._FIX),
            ("Sentence selection", report_reader._MERGE),
        ]:
            page["prompts"].append(dict(name=name, text=prompt))
        for card in page["questions"]:
            card["graph"] = graphs[card["id"]]
        (root / "dashboard.json").write_text(json.dumps(page, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
