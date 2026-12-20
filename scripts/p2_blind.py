"""Blind review of the retired W14 B2 comparison.

Give each independent reader only its own 19 packets and prompt.txt. Keep
votes outside blind/. Only 'support' without --check calls the sentence judge.
"""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path


ROOT = Path("data/p2")
OUT = Path("docs/results/p2")
GOLD = Path("/home/qiurui96/MedicalHarness/data/w14/locked/gold.jsonl")
GOLD_SHA = "073659d1e6a315d2c361d31f0ea799e2bb7b8231610952212cb44d7053f0d745"
QIDS = tuple(f"W14_EXT_{i:02}" for i in range(1, 19))
ARMS = ("STOP", "CAND", "SOURCE")
PAIRS = ("SOURCE-STOP", "SOURCE-CAND", "CAND-STOP")


def evaluator():
    """Load the frozen P1 machinery into a private namespace, never into sys.modules."""
    spec = spec_from_file_location("_p2_review", Path(__file__).with_name("p1_blind.py"))
    engine = module_from_spec(spec)
    spec.loader.exec_module(engine)
    engine.__doc__ = __doc__
    engine.ROOT, engine.OUT = ROOT, OUT
    engine.GOLD, engine.GOLD_SHA = GOLD, GOLD_SHA
    engine.QIDS, engine.ARMS, engine.PAIRS = QIDS, ARMS, PAIRS

    def panel():
        raw = engine.GOLD.read_bytes()
        if sha256(raw).hexdigest() != engine.GOLD_SHA:
            raise ValueError("Changed W14 reference")
        gold = {}
        for line in raw.splitlines():
            row = json.loads(line, object_pairs_hook=engine.hb.unique)
            if row["qid"] in gold or [n["id"] for n in row["nuggets"]] != ["n1", "n2", "n3", "n4"]:
                raise ValueError("Invalid W14 question or target IDs")
            gold[row["qid"]] = dict(question=row["question"], targets=[n["text"] for n in row["nuggets"]])
        if set(gold) != set(QIDS):
            raise ValueError("Incomplete W14 panel")
        return gold

    score = engine.compile_score

    def compile_score(first, second):
        # P1 assigns a literal cohort label after calculating all per-arm measures.
        summary, rows = score(first, second)
        for row in rows:
            row["cohort"] = "W14"
        return summary, rows

    engine.panel = panel
    engine.compile_score = compile_score
    return engine


def main(argv=None):
    evaluator().main(argv)


if __name__ == "__main__":
    main()
