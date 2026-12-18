"""Validate trace prefixes, source binding, candidate IDs and cost across W12 arms."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import scope_synthesis as synth
from scripts.w9_run import questions
from scripts.w12_run import ARMS


def require(ok, message):
    if not ok:
        raise ValueError(message)


def audit(t, base, shared):
    start = len(base["events"])
    require(t["events"][:start] == base["events"], "Baseline mismatch")
    require(t["docs"] == base["docs"], "Document drift")
    e = t["events"][start:]
    pool_index = next(i for i, r in enumerate(e) if r["stage"] == "scope_pool")
    prefix = e[:pool_index + 1]
    if shared is not None:
        require(prefix == shared, "Different candidate pool or upstream calls")
    candidate = prefix[-1]
    pool = candidate["candidates"]
    merge = e[-1]
    require(merge["stage"] == "scope_merge" and merge["answer"] == t["answer"], "Answer drift")
    ids = merge["selected"]
    require(len(ids) == len(set(ids)) and set(ids) <= set(candidate["eligible"]), "Invalid IDs")
    body = [pool[i] for i in ids]
    relation = merge.get("relation")
    decision = next((r["response"] for r in e if r["stage"] == "contrast"), {})
    if relation:
        proof = next(r["response"] for r in e if r["stage"] == "contrast_check")
        require(proof.get("supported") is True, "Unchecked relationship")
        a, b = decision["left"], decision["right"]
        require(a in ids and b in ids and a != b, "Missing side")
        require(synth.independent(SimpleNamespace(**t), pool[a], pool[b]), "Overlapping evidence")
        require(relation["text"] == decision["text"].strip() and
                relation["spans"] == list(dict.fromkeys(pool[a]["spans"] + pool[b]["spans"])),
                "Changed relationship")
        body.append(relation)
    require(merge["fallback"] or body == t["answer"], "Changed facts")
    if merge["fallback"]:
        require(all(r in base["answer"] for r in t["answer"]), "Unchecked fallback")
    branch = e[pool_index + 1:]
    counts = Counter(r["stage"] for r in branch if r.get("usage"))
    require(sum(counts.values()) <= 5 and all(n == 1 for n in counts.values()), "Budget drift")
    def tokens(log):
        return sum(r["usage"]["prompt"] + r["usage"]["completion"] for r in log if r.get("usage"))
    stats = dict(candidates=len(pool), eligible=len(candidate["eligible"]), selected=len(ids),
                 proposed=decision.get("kind", ""), accepted=decision["kind"] if relation else "",
                 fallback=merge["fallback"], shared_tokens=tokens(prefix), branch_tokens=tokens(branch),
                 branch_calls=sum(counts.values()), errors=" ".join(r["stage"] for r in e if r.get("error")))
    return stats, prefix


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    root = p.parse_args().root
    records = []
    errors = Counter()
    for qid, query in questions(root / "generation/questions.jsonl"):
        shared = None
        for arm in ARMS:
            t = json.loads((root / "run" / arm / "traces" / (qid + ".json")).read_text())
            require(t["qid"] == qid and query == t["question"] and not t["verbatim_issues"], "Input drift")
            if arm == "A":
                base = t
                errors.update(e["stage"] for e in t["events"] if e.get("error"))
                continue
            stats, shared = audit(t, base, shared)
            records.append(dict(qid=qid, arm=arm, **stats))
    print("Upstream errors", errors)
    with (root / "audit.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    for k in ARMS[1:]:
        rows = [r for r in records if r["arm"] == k]
        print(k, Counter(r["accepted"] for r in rows), "fallbacks", sum(r["fallback"] for r in rows),
              "errors", Counter(r["errors"] for r in rows if r["errors"]),
              "branches", sum(r["branch_tokens"] for r in rows), "shared", sum(r["shared_tokens"] for r in rows))


if __name__ == "__main__":
    main()
