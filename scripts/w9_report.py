"""Compile the retired W9 split into inspectable paired metrics and dashboard data."""
import argparse
import csv
import json
from math import comb
from pathlib import Path

from medharness import claims, focus, grounding, prompts, result_memory, study_graph
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w8_metrics import check_run, fact_id
from scripts.w9_run import ARMS
from scripts.w9_support import material


def sign_test(w, l):
    n = w + l
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(w, l) + 1)) / 2**n)


def compare(rows, a, b):
    diff = [x[b]["hits"] - x[a]["hits"] for x in rows]
    gains = sum(len(set(x[b]["credited"]) - set(x[a]["credited"])) for x in rows)
    w, t, l = sum(x > 0 for x in diff), diff.count(0), sum(x < 0 for x in diff)
    net = sum(diff)
    return dict(net=net, gained=gains, lost=gains-net, wtl=[w, t, l],
                p=sign_test(w, l), leave_one_out=[net-max(diff), net-min(diff)])


def templates():
    stages = [
        ("Search plan", prompts.PLAN_SYSTEM + "\n" + prompts.PLAN_USER),
        ("Initial synthesis", prompts.COMPOSE_SYSTEM + "\n" + prompts.COMPOSE_USER),
        ("Question routing", focus._ROUTE),
        ("Paper screening", focus._PICK),
        ("Core papers", focus._CORE),
        ("Extraction", result_memory._READ),
        ("Focus writer system", focus._WRITE),
        ("Route guides", "\n\n".join(f"{k}\n{v}" for k, v in focus.GUIDES.items())),
        ("Study map", study_graph._GUIDE),
        ("Scope verification", claims._SCOPE),
        ("Revision verification", claims._REVISION),
        ("Citation check", grounding._SYSTEM),
        ("Offline sentence support", SUPPORT),
    ]
    return [dict(name=k, text=v) for k, v in stages]


def trace_row(trace, g, q, votes, review, arm):
    codes = review["inputs"][arm][g["qid"]]
    cfg = load_config("configs/judge_v2.toml")["llm"]
    if codes != [digest([cfg, SUPPORT, LABELS, material(vars(trace), row)]) for row in trace.answer]:
        raise ValueError("Stale support inputs")
    verdicts = [review["reviews"][k]["result"] for k in codes]
    ids = [fact_id(g["qid"], n["id"]) for n in g["nuggets"]]
    counts = [int(votes[k]["first"]) + int(votes[k]["second"]) for k in ids]
    hits = [k for k, c in zip(ids, counts, strict=True) if c == 2]
    refs, answer = {}, []
    for row in trace.answer:
        answer.append(dict(text=row["text"], refs=row["spans"]))
        for sid in row["spans"]:
            sp = trace.spans[sid]
            d = trace.docs[sp["key"]]
            url = (f"https://pubmed.ncbi.nlm.nih.gov/{d['pmid']}/" if d.get("pmid")
                   else f"https://pmc.ncbi.nlm.nih.gov/articles/{d['pmcid']}/")
            refs[sid] = dict(title=d["title"] or sp["key"], excerpt=sp["text"], url=url)
    panel = dict(votes=counts, supported=sum(x["support"] == "full" for x in verdicts),
                 total=len(answer), answer=answer, refs=refs, tokens=q["gen_tokens"])

    def event(name):
        return next((e for e in reversed(trace.events) if e["stage"] == name), {})

    preview = event("focus_papers")
    writer = event("writer_input")
    reading = event("select")["pool"] if preview else []
    visible = {trace.spans[i]["key"] for i in writer.get("spans", [])}
    cited = {trace.spans[i]["key"] for i in refs}
    promoted = event("primary_selection").get("promotions", {})
    context = event("attribution_audit")
    pmids = set(g["pmids"])
    stats = dict(hits=len(hits), credited=hits, split=counts.count(1),
                 supported=panel["supported"], sentences=len(answer),
                 overreach=sum(v["overreach"] for v in verdicts),
                 tokens=q["gen_tokens"], focus_tokens=q["focus_prompt_tokens"],
                 routed=int(bool(preview)), admitted=len(pmids.intersection(trace.docs)),
                 preview=len(pmids.intersection(preview.get("pool", []))),
                 read=len(pmids.intersection(reading)), visible=len(pmids & visible),
                 cited=len(pmids & cited), promotions=len(promoted),
                 promoted_ref=len(pmids.intersection(promoted)),
                 chars=writer.get("chars", 0), original=writer.get("original_chars", 0),
                 recovered=len(context.get("recovered", [])), excluded=len(context.get("excluded", [])))
    return panel, stats


def diagnostic(t):
    """Post hoc inspection of the candidate. No target labels are joined to the draft."""
    def last(stage):
        return next((e for e in reversed(t.events) if e["stage"] == stage), {})

    selected = last("compose").get("selected", [])
    papers = last("primary_selection").get("promotions", {})
    drafts = []
    for i, row in enumerate(last("focus_write").get("answer", []), 1):
        key = f"A{i}"
        checks = [e for e in t.events if e.get("sentence_id") == key]
        final = next((e for e in checks if e["stage"] == "claim_decision"), {})
        flags = [flag for e in checks if e["stage"] == "locate_result" for flag in e["flags"]]
        drafts.append(dict(id=key, text=row["text"], sources={k: t.spans[k]["text"] for k in row["spans"]},
                           action=final.get("action", "unavailable"), flags=list(dict.fromkeys(flags)),
                           selected=key in selected, revision=(final.get("result") or {}).get("text")))
    return dict(drafts=drafts, promoted=[dict(pmid=k, title=t.docs[k]["title"]) for k in papers])


def compile_report(root):
    gold = read_jsonl(root / "locked/gold.jsonl")
    support = json.loads((root / "support.json").read_text())
    votes = json.loads((root / "votes.json").read_text())
    questions = [dict(id=g["qid"], kind=g["stratum"], question=g["question"],
                      targets=[n["text"] for n in g["nuggets"]], arms={}) for g in gold]
    rows = [dict(qid=g["qid"], kind=g["stratum"]) for g in gold]
    for arm in ARMS:
        path = root / "run" / arm
        checked = check_run(path, gold, read_jsonl(path / "answers.jsonl"),
                            json.loads((path / "manifest.json").read_text()))
        for (q, t, _), g, card, row in zip(checked, gold, questions, rows, strict=True):
            card["arms"][arm], row[arm] = trace_row(t, g, q, votes[arm], support, arm)
            if arm == "D":
                card["diagnostic"] = diagnostic(t)
    totals = {}
    for arm in ARMS:
        totals[arm] = {k: sum(r[arm][k] for r in rows) for k in rows[0][arm] if k != "credited"}
    pairs = {b+"-"+a: compare(rows, a, b) for a, b in ["AD", "AR", "RC", "AB", "CD", "BD"]}
    strata = {}
    for kind in ["clinical_named", "clinical_open", "basic_open", "open"]:
        subset = [r for r in rows if r["kind"].endswith(kind)]
        strata[kind] = dict(n=len(subset), hits={k: sum(r[k]["hits"] for r in subset) for k in ARMS},
                            difference=compare(subset, "A", "D"))
    return dict(questions=questions, prompts=templates(), primary=pairs["D-A"]), dict(totals=totals, pairs=pairs, strata=strata, rows=rows)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    args = p.parse_args()
    root = args.root
    dashboard, metrics = compile_report(root)
    (root / "w9.json").write_text(json.dumps(dashboard, ensure_ascii=False, indent=2) + "\n")
    (root / "summary.json").write_text(json.dumps(metrics, indent=2) + "\n")
    with (root / "paired.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["qid", "stratum", "arm", *metrics["rows"][0]["A"]])
        for r in metrics["rows"]:
            for arm in ARMS:
                values = dict(r[arm], credited=" ".join(r[arm]["credited"]))
                writer.writerow([r["qid"], r["kind"], arm, *values.values()])
    print(json.dumps({k: v for k, v in metrics.items() if k != "rows"}))


if __name__ == "__main__":
    main()
