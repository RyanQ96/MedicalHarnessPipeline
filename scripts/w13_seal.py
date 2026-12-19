"""Seal independent W13 questions without mixing in references."""
import shutil
from medharness import index
from scripts.w9_seal import ROOT, seal, rows, InvalidBatch
from scripts.w12_seal import BATCHES, validate

def seal_batch(week):
    qids = {f"W{week}_EXT_{i:02d}" for i in range(1, 19)}
    three = {q for q in qids if (int(q[-2:]) - 1) % 6 >= 2}
    d = ROOT / f"data/w{week}"
    source = d / "source"
    try:
        validate([g for b in BATCHES for g in rows((source / (b + "_gold.jsonl")).read_bytes(), b)])
        manifest = seal(source, d / "locked", index.pubmed(ROOT / "data/index/pubmed"), ROOT / "eval",
                        qids=qids, strata={b: {v: 6} for b, v in BATCHES.items()}, three=three)
        (d / "generation").mkdir(exist_ok=True)
        shutil.copyfile(d / "locked/questions.jsonl", d / "generation/questions.jsonl")
        print(manifest["n"], manifest["nuggets"], manifest["pmids"], manifest["sha256"])
    except InvalidBatch as exc:
        raise SystemExit(str(exc))


if __name__ == "__main__":
    seal_batch(13)
