"""Offline W6 audit. The annotated TSV is tied to the original traces and is never read by the harness.

One or more source groups can witness a target. A group must fit one actual
writing call. A selected intermediate window without a Writer is diagnostic only.
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from medharness import evaluate, focus, index
from medharness.pipeline import Harness, State
from scripts.demo_funnel import resolve, summarize


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:20]


def together(groups, available):
    return any(group and all(available(sid) for sid in group) for group in groups)


def losses(row, groups, witnesses, decisions, selected, matched):
    """The editor and verifier must retain the target-bearing clauses, not just any nearby text."""
    def present(field):
        return together(groups, lambda sid: witnesses[sid][field])

    if row["basis"] != "full":
        return "uncertain"
    for field, stage in (("retrieved", "retrieval"), ("cached", "passage")):
        if not present(field):
            return stage
    if not (present("initial") or present("focus")):
        return "within" if present("core") else "papers"
    if row["draft"] == "gap":
        return "writer"
    needed = set(row["need"].split())
    if not needed or "-" in needed or not needed <= decisions.keys():
        raise ValueError(f"Missing proposed clauses {row['id']}")
    if not all(decisions[k]["result"] for k in needed):
        return "scope" if row["draft"] == "extra" else "verifier"
    if not needed <= set(selected):
        return "editor"
    if row["reads"] != "FF":
        raise ValueError(f"Reassess semantic support after editing for {row['id']}")
    return "hit" if matched else "judge"


def replay(pmc, t, keys, kind, chars):
    """No LLM, reference answers, target IDs or artificial paper insertion."""
    h = Harness.__new__(Harness)
    h.pmc = pmc
    s = State(t["qid"], t["question"], plan=t["plan"],
              docs={k: deepcopy(t["docs"][k]) for k in keys})
    focus.read_window(h, s, keys, kind, {"max_chars": chars})
    return s


def trace_question(run, gold, annotations, sources, pmc):
    qid = gold["qid"]
    t = json.loads((run / "traces" / f"{qid}.json").read_text())
    judge = json.loads((run / "judge_v2" / f"{qid}.json").read_text())
    signature = digest([gold, t, judge["claims"]])
    events = t["events"]
    flow = [e for e in events if e["stage"] in {"select", "compose", "focus_write"}]
    if [e["stage"] for e in flow] != ["select", "compose", "select", "select", "focus_write", "compose"]:
        raise ValueError(f"Unexpected Writer inputs {qid}")
    initial, draft, middle, last, proposal, final = flow
    short, core = [e for e in events if e["stage"] in ("focus_papers", "focus_core")]
    proposals = {prefix + str(i): a for prefix, event in (("D", draft), ("A", proposal))
                 for i, a in enumerate(event["answer"], 1)}
    decisions = {e["sentence_id"]: e for e in events if e["stage"] == "claim_decision"}
    if (decisions.keys() != proposals.keys() or last["pool"] != core["keys"]
            or [decisions[k]["result"] for k in final["selected"]] != t["answer"]):
        raise ValueError(f"Inconsistent reconciliation {qid}")
    order = list(dict.fromkeys(core["keys"] + core["ranked"] + short["keys"]))
    variants = {}
    for name, size, budget in (("original", len(core["keys"]), 49000), ("four", 4, 49000),
                               ("eight", 8, 49000), ("long", len(core["keys"]), 98000)):
        state = replay(pmc, t, order[:size], short["kind"], budget)
        if name == "original" and (state.evidence != last["spans"] or
                any(state.spans[k]["text"] != t["spans"][k]["text"] for k in state.evidence)):
            raise ValueError(f"Original Writer window did not reproduce for {qid}")
        variants[name] = dict(chars=state.events[-1]["chars"], lines=len(state.evidence),
                              removed=len(set(last["spans"]) - set(state.evidence)),
                              sources=[state.spans[k] for k in state.evidence], hits=[])
    rank = {}
    for rnd in map(str, range(len(t["rounds"]))):
        scores = {k: d["rounds"][rnd] for k, d in t["docs"].items() if rnd in d["rounds"]}
        for pos, k in enumerate(sorted(scores, key=lambda k: (-scores[k], k)), 1):
            rank.setdefault(k, {})[rnd] = pos
    memory = {z["span"] for e in events[:events.index(proposal)] if e["stage"] == "result_memory"
              for z in e["results"]}

    def witness(sid):
        pmid, text = sources[sid]
        doc = t["docs"].get(pmid)
        cached = bool(doc and (text in (doc.get("abstract") or "") or
                              any(text in v["text"] for v in doc["passages"].values())))
        ids = {k for k, sp in t["spans"].items() if sp["key"] == pmid and text in sp["text"]}
        return dict(pmid=pmid, text=text, retrieved=bool(doc), cached=cached, rank=rank.get(pmid, {}),
                    initial=bool(ids.intersection(initial["spans"])), middle=bool(ids.intersection(middle["spans"])),
                    focus=bool(ids.intersection(last["spans"])), extracted=bool(ids & memory),
                    core=pmid in core["keys"], short=pmid in short["keys"], preview=pmid in short["pool"])

    facts = []
    for target in gold["nuggets"]:
        ident = qid.split("_")[-1] + "." + target["id"][1:]
        row = annotations[ident]
        groups = [] if row["spans"] == "-" else [v.split() for v in row["spans"].split(" / ")]
        ids = list(dict.fromkeys(k for group in groups for k in group))
        if digest([signature, {k: sources[k] for k in ids}]) != row["checksum"]:
            raise ValueError(f"Changed trace, gold, score or source {ident}")
        found = {k: witness(k) for k in ids}
        def has(field):
            return together(groups, lambda k: found[k][field])

        for var in variants.values():
            def shown(k):
                pmid, text = sources[k]
                return any(s["key"] == pmid and text in s["text"] for s in var["sources"])
            if row["basis"] == "full" and together(groups, shown):
                var["hits"].append(ident)
        matched = [c["sentence"] for c in judge["claims"] if c["supported"] and target["id"] in c["nuggets"]]
        stage = losses(row, groups, found, decisions, final["selected"], matched)
        if bool(matched) != (stage == "hit") or (row["reads"] == "FF") != (stage in {"hit", "judge"}):
            raise ValueError(f"Unexpected downstream recovery {ident}")
        checks = {k: has(k) for k in ("retrieved", "cached", "initial", "middle", "focus", "extracted", "core")}
        if checks["initial"] and not checks["focus"] and row["basis"] == "full":
            raise ValueError("Include the initial window in intervention counts")
        facts.append(dict(row, stage=stage, target=target["text"], key=target["id"],
                          sources=found, groups=groups, checks=checks, matched=matched))
    for var in variants.values():
        del var["sources"]
    return dict(qid=qid, question=t["question"], facts=facts, replay=variants, shortlist=short["keys"],
                core=core["keys"], selected=final["selected"],
                n_drafts=len(decisions), n_valid=sum(bool(v["result"]) for v in decisions.values()),
                n_old_valid=sum(bool(v["result"]) for k, v in decisions.items() if k.startswith("D")))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run", type=Path)
    ap.add_argument("--index", type=Path, default=Path("data/index"))
    ap.add_argument("--annotations", type=Path, default=Path("docs/results/2026-12-17-w6-trace.tsv"))
    args = ap.parse_args()
    pubmed, pmc = index.pubmed(args.index / "pubmed"), index.pmc(args.index / "pmc")
    path = Path("eval/demo_gold_v2.jsonl")
    # Also validate canonical source probes, verbatim exports, all answer and gold digests.
    original = summarize(args.run, path, Path("docs/results/2026-12-16-w4-source-probes.csv"), pubmed, pmc)
    with args.annotations.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    annotations = {r["id"]: r for r in rows}
    if len(rows) != 40 or len(annotations) != len(rows):
        raise ValueError("Missing or duplicate fact")
    ids = {k for row in rows for k in row["spans"].split() if k not in {"-", "/"}}
    sources = {k: resolve(k, pubmed, pmc) for k in sorted(ids)}
    results = [trace_question(args.run, g, annotations, sources, pmc) for g in evaluate.read_jsonl(path)]
    counts = Counter(f["stage"] for q in results for f in q["facts"])
    print(json.dumps(dict(protocol=original["judge"], papers=original["papers"], stages=counts,
                          questions=results), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
