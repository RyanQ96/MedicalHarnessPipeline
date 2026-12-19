"""Measure early draft choice on the retired W17 panel, preserving per-path costs."""
import json
from pathlib import Path
import sys

from medharness.cli import load_config
from scripts.trace_windows import expansion_spans
from scripts.w8_blind import build, score
from scripts.w12_report import check_votes, load, summarize
from scripts.w16_measure import compare, paired
from scripts.w17_measure import save_csv, stats_for
from scripts.w18_run import ARMS, SOURCE, prefix

PAIRS = ("A1-A3", "R1-R3")


def path_fields(trace):
    events = trace["events"]

    def one(stage):
        (e,) = [e for e in events if e["stage"] == stage]
        return e

    end = next(i for i, e in enumerate(events) if e["stage"] == "intervals")
    drafts = [e for e in events[:end] if e["stage"] == "compose"]
    window = expansion_spans(events)
    retained = next(e["retained"] for e in events if e["stage"] == "select" and "retained" in e)
    narrow = one("route")["kind"] == "focused"
    proposal = (next(e for e in events[end:] if e["stage"] == "compose")
                if narrow else one("focus_write"))

    def valid(source):
        return [e["result"] for e in events if e["stage"] == "claim_decision"
                and e["sentence_id"].startswith(source) and e["result"]]

    return dict(route="narrow" if narrow else "deep", draft=drafts[-1]["answer"],
                retained=retained, leads=one("expand")["leads"], window=window,
                writer_spans=window if narrow else one("writer_input")["spans"],
                proposal=proposal["answer"], papers=one("report_merge")["papers"],
                draft_verified=valid("D"), proposal_verified=valid("A"),
                options=one("report_merge")["options"], merged=one("report_merge")["answer"], final=trace["answer"],
                extra_tokens=sum(d["usage"]["prompt"] + d["usage"]["completion"] for d in drafts[1:]),
                extra_seconds=round(sum(d["usage"]["seconds"] for d in drafts[1:]), 3))


def changes(a, b):
    if a["route"] != b["route"]:
        raise ValueError("Route changed between matched paths")
    keys = ("draft", "leads", "window", "writer_spans", "proposal", "papers",
            "draft_verified", "proposal_verified", "options", "merged", "final")
    return dict(route=a["route"], **{k + "_changed": int(a[k] != b[k]) for k in keys},
                citation_set_changed=int(set(a["retained"]) != set(b["retained"])),
                extra_tokens=b["extra_tokens"], extra_seconds=b["extra_seconds"])


def measure(root):
    gold = [json.loads(s) for s in (SOURCE/"locked/gold.jsonl").read_text().splitlines()]
    runs = {a: root/"run"/a for a in ARMS}
    packets = build(gold, runs, 781342, allow_empty=True)
    if (len(gold) != 12 or load(root/"key.json") != {i: p[1] for i, p in packets.items()}
            or any(doc != load(root/"masked"/f"q{i}.json") for i, (doc, _) in packets.items())):
        raise ValueError("Incomplete or stale masked packets")
    votes = score(gold, packets, load(root/"first.json"), load(root/"second.json"))
    check_votes(gold, votes, ARMS)
    support = load(root/"support.json")
    cfg = load_config("configs/judge_v2.toml")["llm"]
    if support["model"] != cfg["model"] or set(support["inputs"]) != set(ARMS):
        raise ValueError("Unexpected sentence audit")
    rows, questions, comparisons, drift = [], [], [], []
    for i, g in enumerate(gold, 1):
        qid = g["qid"]
        doc, key = packets[str(i)]
        row, rendered, paths = dict(qid=qid), {}, {}
        src = root/"input-source/run"
        initial = load(src/"input"/f"{qid}.json")
        for family in "AR":
            history = load(src/family/"traces"/f"{qid}.json")
            for n in (1, 3):
                a = family + str(n)
                t = load(runs[a]/"traces"/f"{qid}.json")
                expected = prefix(initial, history, family, n).events
                if t["events"][:len(expected)] != expected or t["events"][len(expected)]["stage"] != "intervals":
                    raise ValueError("Wrong early prefix")
                paths[a] = path_fields(t)
                if n == 3:
                    original = path_fields(history)
                    drift.append(dict(qid=qid, arm=a, **{
                        k + "_changed": int(paths[a][k] != original[k]) for k in
                        ("leads", "route", "writer_spans", "proposal", "papers", "final")
                    }))
                ids = next(doc["answers"][alias] for alias, names in key.items() if a in names)
                row[a], rendered[a], _ = stats_for(t, t, g, a, support, cfg, votes, ids)
        for name in PAIRS:
            d = changes(*(paths[a] for a in name.split("-")))
            comparisons.append(dict(**paired(row, name), **d))
        rows.append(row)
        questions.append(dict(id=qid, question=g["question"], targets=[n["text"] for n in g["nuggets"]],
                              arms=rendered))
    totals = summarize(rows, ARMS)
    pairs = {p: compare(rows, p, totals) for p in PAIRS}
    for p in PAIRS:
        for route in ("deep", "narrow"):
            cases = [r for r in comparisons if r["pair"] == p and r["route"] == route]
            numeric = [k for k, v in comparisons[0].items() if isinstance(v, (int, float))]
            pairs[p][route] = dict(n=len(cases), **{
                key: round(sum(c[key] for c in cases), 3) for key in numeric
            })
    summary = dict(totals=totals, rows=rows, pairs=pairs)
    for name, data in dict(summary=summary, notebook=dict(questions=questions), votes=votes).items():
        (root/f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=None if name=="notebook" else 2))
    save_csv(root/"paired.csv", comparisons)
    save_csv(root/"repeat.csv", drift)
    print(json.dumps(dict(totals=totals, pairs=pairs)))


if __name__ == "__main__":
    measure(Path(sys.argv[1]))
