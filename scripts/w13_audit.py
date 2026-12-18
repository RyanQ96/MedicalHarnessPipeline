"""Check nested answers, tally attempted edits and separate cross-source support."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.w13_report import ARMS


def read(path):
    return json.loads(path.read_text())


def audit(root):
    support = read(root / "support.json")
    gold = {g["qid"]: set(g["pmids"]) for g in map(json.loads, (root / "locked/gold.jsonl").read_text().splitlines())}
    notes = {}
    totals = {a: Counter() for a in ARMS}
    rounds = {i: Counter() for i in range(1, 5)}
    for qid in support["inputs"]["A"]:
        traces = {a: read(root / "run" / a / "traces" / (qid + ".json")) for a in ARMS}
        notes[qid] = rec = dict(answers={}, edits=[], audits=[])
        baseline, legacy = traces["A"], traces["B"]
        for branch in (baseline, legacy):
            end = next(i for i, e in enumerate(branch["events"]) if e["stage"] == "compose")
            if branch["events"][:end+1] != baseline["events"][:end+1]:
                raise ValueError(f"Draft mismatch {qid}")
        windows = [set(next(e["papers"] for e in t["events"] if e["stage"] == "scope_selection"))
                   for t in (baseline, legacy)]
        refs = gold[qid]
        rec["retrieval"] = dict(initial=sum("0" in baseline["docs"].get(k, {}).get("rounds", {}) for k in refs),
                                 same_reports=windows[0] == windows[1],
                                 same_references=(windows[0] & refs) == (windows[1] & refs))
        for a, t in traces.items():
            counts = Counter()
            counts["empty"] = int(not t["answer"])
            labels = []
            for r, code in zip(t["answer"], support["inputs"][a][qid], strict=True):
                v = support["reviews"][code]["result"]
                cross = len({t["spans"][i]["key"] for i in r["spans"]}) > 1
                group = "paired" if cross else "single"
                counts[group] += 1
                counts[group + "_full"] += int(v["support"] == "full")
                labels.append(dict(cross=cross, support=v["support"], reason=v["reason"]))
            totals[a].update(counts)
            rec["answers"][a] = labels
        for x, y in zip("AVCD", "VCDE"):
            events = traces[x]["events"]
            if traces[y]["events"][:len(events)] != events:
                raise ValueError(f"Broken prefix {qid} {x} {y}")
        for x, y in zip("VCD", "CDE"):
            rows = traces[x]["answer"]
            if traces[y]["answer"][:len(rows)] != rows:
                raise ValueError(f"Altered previous result {qid}")
        partial = []
        events = traces["E"]["events"]
        for i, e in enumerate(events):
            if e["stage"] == "policy_audit":
                rec["audits"].append(dict(e, text=e["row"]["text"]))
            if e["stage"] == "policy_decision":
                decision = e
                rounds[e["round"]][e["action"]] += 1
            if e["stage"] == "policy_edit":
                counts = rounds[e["round"]]
                status = "accepted" if e["accepted"] else "blocked_" + events[i-1]["stage"]
                counts[status] += 1
                rec["edits"].append(dict(action=decision["action"], target=decision["target"],
                                         status=status, round=e["round"], reason=e["reason"]))
            if e.get("error") and i >= len(traces["A"]["events"]):
                partial.append([e["stage"], e["error"]])
        rec["additional_errors"] = partial
    return dict(totals=totals, rounds=rounds, questions=notes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    result = audit(root)
    (root / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(result["totals"], result["rounds"])
