"""After scoring, locate exact source sentences for development facts in a saved trace.

The probes are hand-selected examples, sometimes only partial evidence. All
diagnostics are separate from answer generation, the gold rows and the judge.
"""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from medharness import diagnose, evaluate, export, index
from medharness.corpus import sentences


def resolve(sid, pubmed, pmc):
    """Recover a source independently of the run, including papers it missed."""
    if sid.startswith("PMC"):
        pid, i = sid.split(".s")
        passage = pmc.get("pid", pid)
        if not passage or not passage.get("pmid"):
            raise ValueError(f"Missing PMC source {sid}")
        pmid, text = passage["pmid"], passage["text"]
    else:
        pmid, i = sid.split("#a")
        text = (pubmed.get("pmid", pmid) or {}).get("abstract", "")
    chunks = sentences(text)
    if not i.isdigit() or int(i) >= len(chunks):
        raise ValueError(f"Missing sentence {sid}")
    return pmid, chunks[int(i)]


def views(trace):
    """Only count inputs actually shown, excluding retained verification-only material."""
    reads = [e for e in trace.events if e["stage"] == "focus_read"]
    writes = [e for e in trace.events if e["stage"] == "focus_write"]
    groups = {}
    if reads:
        groups["visible"] = {i for e in reads for i in e["visible"]}
        groups["extracted"] = {i for e in reads for a in e["findings"] for i in a["spans"]}
    else:
        groups["visible"] = set(next(e["spans"] for e in reversed(trace.events) if e["stage"] == "select"))
    if writes or reads:
        groups["proposed"] = {i for e in writes for a in e["answer"] for i in a["spans"]}
    groups["cited"] = {i for a in trace.answer for i in a["spans"]}
    return groups


def locate(trace, pmid, text, groups):
    """Accept an exact copy of the sentence anywhere in the same paper."""
    doc = trace.docs.get(pmid)
    if not doc:
        return "missing_paper", set()
    if text not in doc["abstract"] and not any(text in p["text"] for p in doc["passages"].values()):
        return "missing_text", set()
    hits = {i for i, sp in trace.spans.items() if sp["key"] == pmid and text in sp["text"]}
    seen = {name for name, ids in groups.items() if hits & ids}
    if "cited" in seen:
        return "cited", seen
    return ("visible_only" if "visible" in seen else "outside_window"), seen


def probe(row, fact, trace, pubmed, pmc, groups):
    ids = row["spans"].split()
    if (row["scope"] not in ("direct", "partial", "unlocated")
            or bool(ids) != (row["scope"] != "unlocated") or len(set(ids)) != len(ids)):
        raise ValueError(f"Invalid probe {row}")
    sources = {sid: resolve(sid, pubmed, pmc) for sid in ids}
    if evaluate.digest([trace.qid, fact, sources])[:16] != row["hash"]:
        raise ValueError(f"Stale probe or changed index for {trace.qid} / {fact['id']}")
    stages, common = {}, set(groups) if ids else set()
    for sid, source in sources.items():
        stages[sid], seen = locate(trace, *source, groups)
        common &= seen
    order = ["missing_paper", "missing_text", "outside_window", "visible_only", "cited"]
    return dict(id=fact["id"], scope=row["scope"], note=row["note"], sources=stages,
                together=sorted(common), stage=min(stages.values(), key=order.index, default="unlocated"))


def papers(trace, gold, pubmed, pmc, groups):
    ranks = {}
    for i in map(str, range(len(trace.rounds))):
        scores = {k: d["rounds"][i] for k, d in trace.docs.items() if i in d["rounds"]}
        for rank, key in enumerate(sorted(scores, key=lambda k: (-scores[k], k)), 1):
            if key in gold["pmids"]:
                ranks.setdefault(key, {})[i] = rank
    read = {e["key"]: e["count"] for e in trace.events if e["stage"] == "read_study"}
    focus = {p for e in trace.events if e["stage"] == "focus_papers" for p in e["keys"]}
    used = {name: {trace.spans[i]["key"] for i in ids} for name, ids in groups.items()}
    for pmid in gold["pmids"]:
        hit = pubmed.get("pmid", pmid)
        fulltext = bool(pmc.get("pmid", pmid))
        expected_in_snapshot = pmid not in gold.get("out_of_corpus_pmids", [])
        if bool(hit or fulltext) != expected_in_snapshot:
            raise ValueError(f"Snapshot changed for {pmid}")
        yield dict(pmid=pmid, abstract=bool(hit and hit.get("abstract")), pmc=fulltext,
                   fetched=pmid in trace.docs, round_ranks=ranks.get(pmid, {}),
                   read=pmid in read, findings=read.get(pmid), focus=pmid in focus,
                   **{name: pmid in keys for name, keys in used.items()})


def summarize(run, gold, probes, pubmed, pmc):
    """Allow a run to contain additional questions. Require every probe and every gold question."""
    rows = evaluate.read_jsonl(run / "answers.jsonl")
    answers = {r["metadata"]["info_need_id"]: r for r in rows}
    if len(rows) != len(answers):
        raise ValueError("Duplicate question ID in run")
    with probes.open(encoding="utf-8", newline="") as f:
        records = list(csv.DictReader(f))
    by_id = {(r["qid"], r["id"]): r for r in records}
    references = evaluate.read_jsonl(gold)
    expected = [(g["qid"], f["id"]) for g in references for f in g["nuggets"]]
    if not expected or set(expected) != by_id.keys() or len(expected) != len(by_id) or len(records) != len(by_id):
        raise ValueError("Missing, duplicate or extra probe")
    protocols, results, total, counts = set(), [], Counter(), Counter()
    for g in references:
        qid = g["qid"]
        row = answers[qid]
        t = SimpleNamespace(**json.loads((run / "traces" / f"{qid}.json").read_text()))
        j = json.loads((run / "judge_v2" / f"{qid}.json").read_text())
        protocols.add((j["judge"], j["protocol"]))
        md = row["metadata"]
        if not row["references"]:
            raise ValueError(f"Missing citations for {qid}")
        field = "record_id" if "record_id" in row["references"][0] else "citation"
        if (t.qid != qid or t.question != g["question"] or not t.answer or export.verbatim_issues(t)
                or export.render(t, md["team_id"], md["submission_id"], field) != row
                or j["answer_hash"] != evaluate.digest(row) or j["gold_hash"] != evaluate.digest(g)):
            raise ValueError(f"Changed answer, trace or gold for {qid}")
        groups = views(t)
        docs = list(papers(t, g, pubmed, pmc, groups))
        for doc in docs:
            total["references"] += 1
            total.update(k for k, v in doc.items() if v is True)
        facts = []
        for fact in g["nuggets"]:
            result = probe(by_id[qid, fact["id"]], fact, t, pubmed, pmc, groups)
            result["match"] = diagnose.match_stage(fact, j["claims"])
            facts.append(result)
        n = sum(f["match"] == "covered" for f in facts)
        if n != j["counts"]["covered"] or len(facts) != j["counts"]["reference"]:
            raise ValueError(f"Inconsistent v2 totals for {qid}")
        counts.update(f["match"] for f in facts)
        results.append(dict(qid=qid, papers=docs, covered=n, facts=facts))
    if len(protocols) != 1:
        raise ValueError("Expected a single v2 protocol")
    by_scope = {k: Counter(f["stage"] for r in results for f in r["facts"] if f["scope"] == k)
                for k in ("direct", "partial", "unlocated")}
    together = {k: Counter(name for r in results for f in r["facts"] if f["scope"] == k
                           for name in f["together"]) for k in ("direct", "partial")}
    return dict(judge=protocols.pop(), papers=total, probes=by_scope, together=together,
                matches=counts, questions=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--gold", type=Path, default=Path("eval/demo_gold_v2.jsonl"))
    parser.add_argument("--probes", type=Path, default=Path("docs/results/2026-12-16-w4-source-probes.csv"))
    parser.add_argument("--index", type=Path, default=Path("data/index"))
    args = parser.parse_args()
    report = summarize(args.run, args.gold, args.probes, index.pubmed(args.index / "pubmed"),
                       index.pmc(args.index / "pmc"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
