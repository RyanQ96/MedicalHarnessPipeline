"""Read-only diagnosis of cached v2 decisions. Run with python -m scripts.audit_disagreements.

Counts use one supported claim at a time. Never merge partial elements from different
claims or count an overturned match as a new reference fact.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from medharness.evaluate import digest
from medharness.pilot import load
from medharness.strict import rubric
from scripts import cross_family


def priorities(keys, writer, independent):
    """Join blinded reviews by ID. Keep unanchored verdicts, preserving the W3 sample."""
    by_model = []
    ids = {k["id"] for k in keys}
    for rows in (writer, independent):
        idx = {r["id"]: r for r in rows}
        if len(keys) != len(ids) or len(idx) != len(rows) or idx.keys() != ids:
            raise ValueError("Expected one review per ID from each reviewer")
        if any(type(r["decision"]) is not bool for r in rows):
            raise ValueError("Incomplete verdict")
        by_model.append(idx)
    for key in keys:
        votes = [model[key["id"]] for model in by_model]
        support = key["task"] == "support" and key["v2"] and not any(v["decision"] for v in votes)
        veto = key["task"] == "match" and key["recheck"] and not key["v2"] and all(v["decision"] for v in votes)
        if support or veto:
            yield dict(id=key["id"], task=key["task"], sources=key["sources"],
                       unanchored=[v["usage"]["model"] for v in votes if not v["anchored"]])


def stages(gold, claims):
    """Assign each reference fact to its furthest observed v2 step on any supported claim."""
    supported = [c for c in claims if c["supported"]]
    facts, vetoes, passed = {}, [], 0
    for nid, fact in rubric(gold).items():
        elements = set(fact["required"])
        best = 0
        for c in supported:
            gaps = c["missing"][nid]
            if (nid in c["nuggets"]) != (not gaps):
                raise ValueError("v2 match conflicts with recorded gaps")
            if not gaps:
                best = 4
                passed += 1
            elif any(x.startswith("recheck:") for x in gaps):
                best = max(best, 3)
                vetoes.append(dict(fact=nid, sentence=c["sentence"], missing=gaps))
            elif gaps == ["entails"]:
                best = max(best, 2)
            elif elements.difference(gaps):
                best = max(best, 1)
        facts[nid] = ("none", "partial", "entails_rejected", "veto", "covered")[best]
    return dict(claims=len(claims), supported=len(supported), first_pass_pairs=passed + len(vetoes),
                vetoes=vetoes, facts=facts)


def demo(run):
    rows = load(run / "answers.jsonl")
    answers = {r["metadata"]["info_need_id"]: r for r in rows}
    if len(rows) != len(answers):
        raise ValueError("Duplicate question")
    result = {}
    for gold in load("eval/demo_gold_v2.jsonl"):
        qid = gold["qid"]
        cache = json.loads((run / "judge_v2" / f"{qid}.json").read_text())
        if (cache["protocol"] != "296b90300667bd42" or cache["answer_hash"] != digest(answers[qid])
                or cache["gold_hash"] != digest(gold)):
            raise ValueError(f"Changed v2 inputs for {qid}")
        row = stages(gold, cache["claims"])
        if sum(v == "covered" for v in row["facts"].values()) != cache["counts"]["covered"]:
            raise ValueError(f"Inconsistent coverage for {qid}")
        result[qid] = row
    counts = Counter(stage for row in result.values() for stage in row["facts"].values())
    return dict(run=str(run), counts=counts, questions=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=Path("data/w3/original-revised"))
    parser.add_argument("--priority", action="store_true", help="Also identify the W3 calibration disagreements")
    args = parser.parse_args()
    result = demo(args.run)
    if args.priority:
        path = Path("data/w2/calibration")
        cross = load("data/w3/cross/reviews.jsonl")
        if any(r["rubric"] != cross_family.RUBRIC or r["usage"]["model"] != cross_family.MODEL
               or r["usage"]["revision"] != cross_family.REVISION for r in cross):
            raise ValueError("Unexpected W3 review model or rubric")
        result["priority"] = list(priorities(cross_family.frozen(path, "private"),
                                              cross_family.frozen(path, "reviews"), cross))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
