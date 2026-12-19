"""Validate the actual experimental contrasts from the immutable W14 event logs."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.w14_run import ARMS


def require(ok, arm, message):
    if not ok:
        raise ValueError(f"{arm}: {message}")


def events(trace, stage):
    return [e for e in trace["events"] if e["stage"] == stage]


def audit_question(traces, refs):
    """Verify pairing by exact draft, intervention prefixes and ordered span IDs."""
    base = traces["A"]
    first = events(base, "compose")[0]
    n = base["events"].index(first) + 1
    spans = events(base, "select")[0]["spans"]
    record = {}
    for arm in ARMS:
        trace = traces[arm]
        log = trace["events"]
        require(trace["qid"] == base["qid"] and trace["question"] == base["question"] and
                log[:n] == base["events"][:n], arm, "mismatched shared draft")
        require(not any(e["stage"] == "policy_decision" for e in log), arm, "late agent active")
        steps = events(trace, "w14_step")
        cap = 0 if arm == "A" else int(arm[1])
        require(len(steps) == cap or (len(steps) == 1 and cap == 2 and steps[0]["action"] == "STOP"),
                arm, "round count")
        if cap == 2:
            earlier = traces[arm[0]+"1"]["events"]
            end = next(i for i, e in enumerate(earlier, 1) if e["stage"] == "w14_step")
            require(log[:end] == earlier[:end], arm, "different first steps")
        if arm.startswith("E"):
            other = traces["D"+arm[1]]
            keys = ("round", "action", "target", "new_docs", "new_spans", "evidence")
            for d, e in zip(events(other, "w14_step"), steps, strict=True):
                require(all(d[k] == e[k] for k in keys), arm, "unmatched retrieval")
                require(all(trace["spans"][sid] == other["spans"][sid] for sid in e["evidence"]),
                        arm, "different source excerpts")
        before = spans
        detail = Counter()
        for i, step in enumerate(steps, 1):
            action = step["action"]
            require(i == step["round"], arm, "step order")
            require(step["new_spans"] == len(set(step["evidence"]) - set(before)), arm, "source count")
            if arm[0] in "BC":
                expected = "REWRITE" if arm[0] == "B" else "MEMORY_REWRITE"
                require(action == expected and step["evidence"] == spans, arm, "fixed evidence")
            if arm[0] in "BD":
                require(not step["hints"], arm, "unexpected early memory")
            before = step["evidence"]
            detail[action] += 1
            detail["hint_steps"] += step["hints"]
            detail["changed_steps"] += step["changed"]
            detail["new_docs"] += step["new_docs"]
            detail["new_spans"] += step["new_spans"]
        if steps:
            stop = log.index(steps[-1])
            early = log[n:stop+1]
            if arm[0] in "BD":
                require(not any(e["stage"] == "result_memory" for e in early), arm, "memory cache leak")
            if arm[0] in "BC":
                require(not any(e["stage"] in ("select", "retrieve", "policy", "action") for e in early),
                        arm, "unexpected acquisition")
            calls = [e for e in early if e["stage"] == "compose"]
            require(len(calls) == len(steps) - detail["STOP"], arm, "missing composition")
            require(all(not (e.get("usage") or {}).get("replayed") for e in calls), arm, "replayed writer")
            detail["early_tokens"] = sum(u["prompt"]+u["completion"] for e in early if (u := e.get("usage")))
        detail["any_hints"] = int(any(e["hints"] for e in steps))
        detail["any_span_change"] = int(any(e["evidence"] != spans for e in steps))
        detail["any_draft_change"] = int(any(e["changed"] for e in steps))
        detail["answer_changed"] = int(trace["answer"] != base["answer"])
        detail["text_changed"] = int([r["text"] for r in trace["answer"]] !=
                                     [r["text"] for r in base["answer"]])
        if cap == 2:
            detail["answer_changed_vs_first"] = int(trace["answer"] != traces[arm[0]+"1"]["answer"])
        window = set(events(trace, "scope_selection")[-1]["papers"])
        baseline = set(events(base, "scope_selection")[-1]["papers"])
        detail["window_ref_gained"] = len((window - baseline) & refs)
        detail["window_ref_lost"] = len((baseline - window) & refs)
        detail["same_reference_window"] = int(window & refs == baseline & refs)
        detail["same_window"] = int(window == baseline)
        detail["incomplete"] = sum(e.get("error") == "incomplete" for e in log)
        detail["reused"] = sum(bool((e.get("usage") or {}).get("replayed")) for e in log)
        record[arm] = detail
    return record


def audit(root):
    totals = {a: Counter() for a in ARMS}
    questions = {}
    for line in (root / "locked/gold.jsonl").read_text().splitlines():
        g = json.loads(line)
        qid = g["qid"]
        traces = {a: json.loads((root / "run" / a / "traces" / (qid + ".json")).read_text()) for a in ARMS}
        row = questions[qid] = audit_question(traces, set(g["pmids"]))
        for a in ARMS:
            totals[a].update(row[a])
    return dict(totals=totals, questions=questions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    result = audit(root)
    (root / "audit.json").write_text(json.dumps(result, indent=2))
    print("Matched", len(result["questions"]), "questions", len(ARMS), "arms")
