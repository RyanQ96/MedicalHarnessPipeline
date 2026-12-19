"""Replay masked scoring, sentence checks and source attribution from the frozen W17 run."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys

from medharness.cli import load_config
from scripts.w8_blind import build, score
from scripts.w8_metrics import fact_id
from scripts.w12_report import load, check_votes, summarize
from scripts.w16_measure import measure_trace, paired, compare
from scripts.w16_notebook import sources

ARMS = "ACDRB"
PAIRS = ["B-A", "R-A", "B-R", "C-A", "D-C", "B-C", "D-A"]


def intact(t, traces, upstream, arm):
    n = len(upstream["events"])
    if t["events"][:n] != upstream["events"] or any(e["stage"] == "compose" for e in upstream["events"]):
        raise ValueError("Initial stages differ")
    if arm in "CD":
        a = traces["A"]
        if t["events"][:len(a["events"])] != a["events"]:
            raise ValueError("Different late-edit baseline")
    if arm == "B":
        r = traces["R"]
        if t["events"][:len(r["events"])] != r["events"]:
            raise ValueError("Different pre-audit path")
        decisions = [e for e in t["events"] if e["stage"] == "dependency_decision"]
        expected = [i for i, row in enumerate(r["answer"], 1)
                    if len({r["spans"][j]["key"] for j in row["spans"]}) > 1]
        if [e["index"] for e in decisions] != expected:
            raise ValueError("Missing audit or single-paper decision")
        removed = {e["index"] for e in decisions if e["removed"]}
        if [row for i, row in enumerate(r["answer"], 1) if i not in removed] != t["answer"]:
            raise ValueError("Audit exceeded its allowed changes")


def stats_for(t, base, g, arm, support, cfg, votes, ids):
    stats = measure_trace(t, base, g, arm, support, cfg)
    qid = g["qid"]
    codes = support["inputs"][arm][qid]
    judged = [support["reviews"][key]["result"] for key in codes]
    full = {i for i, v in zip(ids, judged, strict=True) if v["support"] == "full"}
    cited = {i for a in t["answer"] for i in a["spans"]}
    papers = {t["spans"][i]["key"] for i in cited}
    checks, missing = [], []
    credited, with_support = [], []
    for gold in g["nuggets"]:
        k = fact_id(qid, gold["id"])
        v = votes[arm][k]
        checks.append(int(v["first"])+int(v["second"]))
        if v["both"]:
            credited.append(k)
            if all(any(set(group) <= full for group in groups) for groups in v["groups"]):
                with_support.append(k)
        else:
            missing.append(dict(arm=arm, qid=qid, target=k, split=int(v["first"] != v["second"]),
                                article_cited=int(gold["source_pmid"] in papers),
                                lines_cited=int(set(gold["source_span_ids"]) <= cited),
                                text=gold["text"], pmid=gold["source_pmid"],
                                line_ids=" ".join(gold["source_span_ids"])))
    stats.update(credited=credited, facts=len(checks), both=len(credited), split=checks.count(1),
                 first=sum(votes[arm][fact_id(qid, n["id"])]["first"] for n in g["nuggets"]),
                 second=sum(votes[arm][fact_id(qid, n["id"])]["second"] for n in g["nuggets"]),
                 grounded=len(with_support), missing=len(missing), empty=int(not ids),
                 missing_cited=sum(v["article_cited"] for v in missing),
                 missing_lines=sum(v["lines_cited"] for v in missing))
    # W16 positional edits are undefined when generative paths have different sentence counts.
    for field in ("edits", "edited_supported", "changed_questions"):
        stats.pop(field)
    events = [e for e in t["events"] if e["stage"].startswith(("dependency_", "binding_"))
              or e["stage"] in ("question_links", "report_links")]
    rows = [dict(r, **{k: j[k] for k in ("support", "overreach", "reason")})
            for r, j in zip(t["answer"], judged, strict=True)]
    entry = dict(answer=rows, refs=sources(t, rows, events), events=events, votes=checks)
    return stats, entry, missing


def save_csv(path, records):
    with path.open("w", newline="") as f:
        if records:
            w = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(records)


def compile_report(root):
    gold = [json.loads(line) for line in (root/"locked/gold.jsonl").read_text().splitlines()]
    qids = {f"W17_EXT_{i:02d}" for i in range(1, 13)}
    if len(gold) != 12 or {g["qid"] for g in gold} != qids or any(len(g["nuggets"]) != 4 for g in gold):
        raise ValueError("Incomplete cohort")
    runs = {a: root/"run"/a for a in ARMS}
    packets = build(gold, runs, 781342, allow_empty=True)
    if load(root/"key.json") != {i: p[1] for i, p in packets.items()}:
        raise ValueError("Inconsistent masking")
    votes = score(gold, packets, load(root/"first.json"), load(root/"second.json"))
    check_votes(gold, votes, ARMS)
    support = load(root/"support.json")
    cfg = load_config("configs/judge_v2.toml")["llm"]
    if support["model"] != cfg["model"] or set(support["inputs"]) != set(ARMS):
        raise ValueError("Unexpected support model or arms")
    if any(set(by_q) != qids for by_q in support["inputs"].values()):
        raise ValueError("Incomplete support coverage")
    rows, questions, missed, diagnostics = [], [], [], {}
    for i, g in enumerate(gold, 1):
        qid = g["qid"]
        doc, key = packets[str(i)]
        upstream = load(root/"run/input"/(qid+".json"))
        traces = {a: load(path/"traces"/(qid+".json")) for a, path in runs.items()}
        row, rendered = dict(qid=qid), {}
        for a, t in traces.items():
            intact(t, traces, upstream, a)
            ids = next(doc["answers"][alias] for alias, versions in key.items() if a in versions)
            control = traces["A"] if a in "CD" else t
            stats, rendered[a], misses = stats_for(t, control, g, a, support, cfg, votes, ids)
            row[a] = stats
            missed.extend(misses)
            d = diagnostics.setdefault(a, Counter())
            for e in t["events"]:
                if e.get("error"):
                    d["error_"+e["stage"]] += 1
                if e["stage"] in ("question_links", "report_links"):
                    d[e["stage"]] += len(e["links"])
                    d[e["stage"]+"_rejected"] += e["rejected"]
                if e["stage"] == "dependency_decision":
                    d[e["reason"]] += 1
                    d["removed"] += int(e["removed"])
                if e["stage"] == "binding_decision":
                    d["accepted" if e["accepted"] else "rejected"] += 1
        rows.append(row)
        questions.append(dict(id=qid, question=g["question"], targets=[n["text"] for n in g["nuggets"]],
                              arms=rendered))
    totals = summarize(rows, ARMS)
    pairs = {p: compare(rows, p, totals) for p in PAIRS}
    summary = dict(totals=totals, rows=rows, pairs=pairs, diagnostics=diagnostics)
    for name, data in dict(votes=votes, summary=summary, notebook=dict(questions=questions)).items():
        (root/f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=None if name=="notebook" else 2))
    save_csv(root/"paired.csv", [paired(r, p) for r in rows for p in PAIRS])
    save_csv(root/"misses.csv", missed)
    print(json.dumps(dict(totals=totals, pairs=pairs, diagnostics=diagnostics)))


if __name__ == "__main__":
    compile_report(Path(sys.argv[1]))
