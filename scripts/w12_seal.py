"""Check provisional conflict labels and isolate question-only input."""
from collections import Counter
from pathlib import Path
import shutil
from medharness import index
from scripts.w9_seal import ROOT, seal, rows, require, InvalidBatch

BATCHES = dict(named="clinical_named", open="clinical_open", basic="basic_open")
QIDS = {f"W12_EXT_{i:02d}" for i in range(1, 19)}
THREE = {q for q in QIDS if (int(q[-2:]) - 1) % 6 >= 2}


def validate(gold):
    counts = Counter()
    for g in gold:
        qid = g["qid"]
        conflicts = g.get("conflicts")
        require(isinstance(g.get("contrast_reason"), str) and g["contrast_reason"].strip(), qid, "reason")
        require(isinstance(conflicts, list) and len(conflicts) <= 1, qid, "conflicts")
        if conflicts:
            c = conflicts[0]
            sides = {n["id"]: n["source_pmid"] for n in g["nuggets"]}
            require(all(c.get(k) in sides for k in ("left", "right")) and
                    sides[c["left"]] != sides[c["right"]] and isinstance(c.get("text"), str)
                    and c["text"].strip(), qid, "two sources")
            counts[g["stratum"]] += 1
    require(counts == dict.fromkeys(BATCHES.values(), 3), "batch", "balance")


if __name__ == "__main__":
    d = ROOT / "data/w12"
    source = d / "source"
    try:
        validate([g for b in BATCHES for g in rows((source / (b + "_gold.jsonl")).read_bytes(), b)])
        manifest = seal(source, d / "locked", index.pubmed(ROOT / "data/index/pubmed"), ROOT / "eval",
                        qids=QIDS, strata={b: {v: 6} for b, v in BATCHES.items()}, three=THREE)
        shutil.copyfile(d / "locked/questions.jsonl", d / "generation/questions.jsonl")
        print(manifest["n"], manifest["nuggets"], manifest["pmids"], manifest["sha256"])
    except InvalidBatch as exc:
        raise SystemExit(str(exc))
