"""Seal independent W13 questions without mixing in references."""
import shutil
from medharness import index
from scripts.w9_seal import ROOT, seal, rows, InvalidBatch
from scripts.w12_seal import BATCHES, validate

QIDS = {f"W13_EXT_{i:02d}" for i in range(1, 19)}
THREE = {q for q in QIDS if (int(q[-2:]) - 1) % 6 >= 2}


if __name__ == "__main__":
    d = ROOT / "data/w13"
    source = d / "source"
    try:
        validate([g for b in BATCHES for g in rows((source / (b + "_gold.jsonl")).read_bytes(), b)])
        manifest = seal(source, d / "locked", index.pubmed(ROOT / "data/index/pubmed"), ROOT / "eval",
                        qids=QIDS, strata={b: {v: 6} for b, v in BATCHES.items()}, three=THREE)
        shutil.copyfile(d / "locked/questions.jsonl", d / "generation/questions.jsonl")
        print(manifest["n"], manifest["nuggets"], manifest["pmids"], manifest["sha256"])
    except InvalidBatch as exc:
        raise SystemExit(str(exc))
