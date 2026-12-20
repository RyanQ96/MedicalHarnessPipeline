"""Blind W12 G review and per-paper contribution diagnostics.

Give each independent reader only its own prompt.txt and 19 packets. Keep
votes outside blind/. Only 'support' without --check calls the sentence judge.
"""
from hashlib import sha256
import json
from pathlib import Path

from scripts import p2_blind


ROOT = Path("data/p3")
OUT = Path("docs/results/p3")
GOLD = Path("/home/qiurui96/MedicalHarness/data/w12/locked/gold.jsonl")
GOLD_SHA = "bf7699acb850d6540a2e4fd5104720da1ebce57b068ddbd18daf3d7c2d139b0d"
QIDS = tuple(f"W12_EXT_{i:02}" for i in range(1, 19))
ARMS = ("STOP", "N", "E")
PAIRS = ("E-STOP", "E-N", "N-STOP")


def reference_support(trace, verdicts):
    """Invert w9_support.material's sentence-local numbering, counting one link per paper."""
    details = []
    totals = {prefix + field: 0 for prefix in ("", "multi_")
              for field in ("reference_links", "contributing_links", "all_contributing_full")}
    for number, (row, verdict) in enumerate(zip(trace["answer"], verdicts, strict=True), 1):
        keys = dict.fromkeys(trace["spans"][sid]["key"] for sid in row["spans"])
        refs = {f"r{i}": dict(key=key, contributes=verdict[f"r{i}_contributes"])
                for i, key in enumerate(keys, 1)}
        if not refs or any(type(r["contributes"]) is not bool for r in refs.values()):
            raise ValueError("Missing or invalid paper contributions")
        count = sum(r["contributes"] for r in refs.values())
        complete = verdict["support"] == "full" and count == len(refs)
        details.append(dict(sentence=number, refs=refs, all_contributing_full=complete))
        for prefix in (("", "multi_") if len(refs) > 1 else ("",)):
            totals[prefix + "reference_links"] += len(refs)
            totals[prefix + "contributing_links"] += count
            totals[prefix + "all_contributing_full"] += int(complete)
    return details, totals


def evaluator():
    """Each call gets a private P2 engine. Keep its rubric, masking and support decisions."""
    engine = p2_blind.evaluator()
    engine.__doc__ = __doc__
    engine.ROOT, engine.OUT = ROOT, OUT
    engine.GOLD, engine.GOLD_SHA = GOLD, GOLD_SHA
    engine.QIDS, engine.ARMS, engine.PAIRS = QIDS, ARMS, PAIRS

    def panel():
        raw = engine.GOLD.read_bytes()
        if sha256(raw).hexdigest() != engine.GOLD_SHA:
            raise ValueError("Changed W12 reference")
        gold = {}
        for line in raw.splitlines():
            row = json.loads(line, object_pairs_hook=engine.hb.unique)
            if row["qid"] in gold or [n["id"] for n in row["nuggets"]] != ["n1", "n2", "n3", "n4"]:
                raise ValueError("Invalid W12 question or target IDs")
            gold[row["qid"]] = dict(question=row["question"], targets=[n["text"] for n in row["nuggets"]])
        if set(gold) != set(QIDS):
            raise ValueError("Incomplete W12 panel")
        return gold

    score = engine.compile_score

    def compile_score(first, second):
        summary, rows = score(first, second)
        # Join contribution flags to the same sealed traces, after primary scoring.
        traces, _, seal = engine.sealed()
        if seal != summary["audit"]["seal"]:
            raise ValueError("Changed inputs during scoring")
        for row in rows:
            row["cohort"] = "W12"
            for arm, item in row["arms"].items():
                trace = traces[row["qid"]][arm]
                item["reference_support"], counts = reference_support(trace, item["verdicts"])
                item["stats"].update(counts)
                total = summary["all"]["arms"][arm]
                for field, value in counts.items():
                    total[field] = total.get(field, 0) + value
        return summary, rows

    engine.panel = panel
    engine.compile_score = compile_score
    return engine


def main(argv=None):
    evaluator().main(argv)


if __name__ == "__main__":
    main()
