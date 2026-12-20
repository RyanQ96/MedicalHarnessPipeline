"""Grade source accessibility only after the bounded EF4C decisions are saved."""
from hashlib import sha256
import json
from pathlib import Path

from medharness.evidence_first import _POOLED
from scripts.ef3_run import checkpoint
from scripts.ef4a_run import archive
from scripts.ef4c_pool import abstract_ids


def gold(path):
    return {r["qid"]: r for r in map(json.loads, path.read_text().splitlines())}


def old_candidate(run, qid, cids):
    root = Path("data", run.split("/")[0])
    src = Path("data", run, "traces", qid + ".json")
    digests = {p: d for d, p in (v.split() for v in (root / "outputs.sha256").read_text().splitlines())}
    if sha256(src.read_bytes()).hexdigest() != digests[str(src)]:
        raise ValueError("Changed upstream record")
    t = json.loads(src.read_bytes())
    pool = next(e for e in t["events"] if e["stage"] == "scope_pool")
    rows = []
    for cid in cids:
        z = pool["candidates"][cid]
        good = [i for i, e in enumerate(t["events"], 1) if e["stage"] == "study_check"
                and e["accepted"] and e["candidate"] == z]
        if not good or cid in pool["eligible"] or z in t["answer"]:
            raise ValueError(f"Expected a checked and excluded candidate {cid}")
        rows.append(dict(run=run, qid=qid, candidate=cid, approved=good,
                         text=z["text"], citations=z["spans"]))
    return rows


def evaluate(qid, d, trace, ref):
    s = checkpoint(qid)
    if ref["question"] != d["question"] or d["initial_sources"] != s.evidence:
        raise ValueError("Question mismatch")
    skipped = {k for k, doc in s.docs.items()
               if _POOLED.search((doc["title"] or "") + " " + (doc["abstract"] or ""))
               and not _POOLED.search(s.question)}
    keys = {sid: v["key"] for sid, v in s.spans.items()}
    for k in d["pool"] + d["window"]:
        for sid in abstract_ids(s, [k]):
            keys[sid] = k

    def filtered(ids):
        return {sid for sid in ids if keys[sid] not in skipped and s.spans.get(sid, {}).get("view") != "title"}

    initial = set(d["initial_sources"])
    first = filtered(initial)
    # Direct anchors are the final source line for each archived target. Check
    # that this agrees with the independent result-line audit when visible.
    targets = {str(int(qid[-2:])) + "." + r["id"][1:]: r["source_span_ids"] for r in ref["nuggets"]}
    audit = json.loads(Path("docs/results/ef4b/audit.json").read_text())[qid]
    for t in audit["targets"]:
        if t["results"] and targets[t["id"]][-1] not in t["results"]:
            raise ValueError("Direct-line definitions disagree")

    def visible(ids):
        return dict(direct=[k for k, group in targets.items() if group[-1] in ids],
                    bundles=[k for k, group in targets.items() if set(group) <= ids])

    def index(keys, k):
        return keys.index(k) + 1 if k in keys else None

    scenarios = []
    for c in d["scenarios"]:
        enabled = c["triggered"]
        same = abstract_ids(s, c["reread"])
        fresh = set(c["sources"]) - initial
        ready = first | filtered(c["sources"])
        if c["name"] == "observed":
            records = [e for e in trace["events"] if e["stage"] == "resolve_gap"]
            actual = {i for e in trace["events"] if e["stage"] == "evidence_ids" for i in e["sources"]}
            if (bool(records) != enabled or (records and records[0]["sources"] != c["sources"])
                    or actual != ready):
                raise ValueError("The recorded input lines differ from the replay")
        scenarios.append(dict(name=c["name"], reopened=c["reopened"], triggered=enabled,
              same=c["reread"], opened=c["reranked"], baseline=c["old_top2"],
              ranked={r["source_pmid"]: index(c["ranking"], r["source_pmid"]) if enabled else None
                      for r in ref["nuggets"]}, additional=len(fresh), additional_after=len(filtered(fresh)),
              incremental_by_paper={k: sum(keys[i] == k for i in fresh) for k in c["reread"]+c["reranked"]},
              skipped=sorted({keys[i] for i in fresh if keys[i] in skipped}),
              reread=visible(first | filtered(same)), old=visible(first | filtered(c["old_sources"])),
              prefilter=visible(initial | set(c["sources"])), final=visible(ready)))
    return dict(question=d["question"], first=visible(first),
                requirements=[r["requirement"] for r in d["initial"]], prior=d["anchors"],
                time=d["time_audit"], targets=targets,
                pool_rank={r["source_pmid"]: index(d["pool"], r["source_pmid"]) for r in ref["nuggets"]},
                scenarios=scenarios)


def main():
    from argparse import ArgumentParser
    p = ArgumentParser(description=__doc__)
    p.add_argument("--w17", type=Path, required=True)
    args = p.parse_args()
    refs = {**gold(args.w17), **gold(Path("docs/results/ef2/gold.jsonl"))}
    pool = json.loads(Path("data/ef4c/pool.json").read_bytes())
    traces = {t["qid"]: t for t in archive()}
    if traces.keys() != pool.keys():
        raise ValueError("Different case panels")
    rows = {q: evaluate(q, d, traces[q], refs[q]) for q, d in pool.items()}
    totals = {}
    for key in ("observed", "reopen_all", "time_probe"):
        selected = [next((c for c in r["scenarios"] if c["name"] == key), r["scenarios"][0]) for r in rows.values()]
        total = {step: {kind: sum(len(c[step][kind]) for c in selected) for kind in ("direct", "bundles")}
                 for step in ("reread", "old", "final")}
        total["first"] = {kind: sum(len(r["first"][kind]) for r in rows.values()) for kind in ("direct", "bundles")}
        total.update({f: sum(c[f] for c in selected) for f in ("additional", "additional_after", "triggered")})
        totals[key] = total
    examples = old_candidate("ef/run/A", "W17_EXT_01", ["C5"]) + old_candidate(
        "ef2/run/D", "EF2_EXT_03", ["C6", "C8"])
    result = dict(rows=rows, totals=totals, excluded=examples)
    path = Path("docs/results/ef4c/summary.json")
    text = json.dumps(result, indent=2) + "\n"
    if path.exists() and text != path.read_text():
        raise ValueError("Summary changed")
    if not path.exists():
        path.write_text(text)
    print(totals)


if __name__ == "__main__":
    main()
