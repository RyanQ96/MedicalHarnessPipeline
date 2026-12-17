"""Second semantic check of v3 positives on just the selected original sentences.

Use calibration.review_one on tasks(...) and cache by the full task input digest.
The reviewer sees neither the v3 decision nor its evidence, and can only veto.
Reusing the same model tests the protocol, not independent medical agreement.
"""

from . import calibration, context_judge
from .evaluate import digest


RUBRIC = digest([calibration.RUBRIC, calibration.SCHEMA])
PROTOCOL = digest(["selected-sentence-recheck", context_judge.PROTOCOL, RUBRIC])[:16]


def _index(rows, key):
    result = {key(row): row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate input")
    return result


def tasks(answers, gold, rows):
    """Validate the full single-nugget v3 run. Review full matches, even if support failed."""
    by_q = _index(answers, lambda a: a["metadata"]["info_need_id"])
    original = _index(rows, lambda r: r["id"])
    seen, pairs = set(), {}
    for qid, g in _index(gold, lambda g: g["qid"]).items():
        if qid not in by_q or by_q[qid]["metadata"].get("info_need", g["question"]) != g["question"]:
            raise ValueError(f"Missing or mismatched question {qid}")
        answer = by_q[qid]
        sentences = {i: obj[f"sentence{i}"]["text"] for i, obj in enumerate(answer["sentences"], 1)}
        for n in g["nuggets"]:
            uid = qid + "/" + n["id"]
            row = original.get(uid)
            if (uid in seen or not row or row["qid"] != qid or row["protocol"] != context_judge.PROTOCOL
                    or row["answer_hash"] != digest(answer) or row["gold_hash"] != digest(dict(g, nuggets=[n]))
                    or len(row["facts"]) != 1 or row["facts"][0]["id"] != n["id"]):
                raise ValueError(f"Missing, duplicate or stale v3 judgment {uid}")
            seen.add(uid)
            f = row["facts"][0]
            full = f["match"] == "full"
            if f["covered"] is not (full and f["support"] == "supported" and not f["risk"]):
                raise ValueError(f"Inconsistent v3 coverage {uid}")
            if not full:
                continue
            ids = f["sentences"]
            if (not ids or any(type(i) is not int or i not in sentences for i in ids)
                    or ids != sorted(set(ids))):
                raise ValueError(f"Invalid sentence links {uid}")
            pairs[uid] = dict(id=uid, task="match", question=g["question"], nugget=n["text"],
                              claim="\n".join(sentences[i] for i in ids))
    if not seen or original.keys() != seen:
        raise ValueError("Empty run or extra v3 judgments")
    return pairs


def combine(answers, gold, rows, reviews):
    """Retain the whole denominator and report unanchored decisions separately.

    accepted applies the reviewer's verdict alone to previously covered items.
    covered additionally requires its target focus and positive quote to be exact.
    """
    pairs = tasks(answers, gold, rows)
    by_id = _index(reviews, lambda r: r["id"])
    if by_id.keys() != pairs.keys():
        raise ValueError("Need exactly one recheck for every full match")
    results = {}
    for row in rows:
        uid, f = row["id"], row["facts"][0]
        decision = anchored = None
        if uid in pairs:
            p, review = pairs[uid], by_id[uid]
            decision = review["decision"]
            focus, quote = review["focus"], review["quote"]
            anchored = bool(focus.strip() and focus in p["nugget"] and
                            (not decision or (quote.strip() and quote in p["claim"])))
            if (review["rubric"] != RUBRIC or type(decision) is not bool
                    or review["anchored"] is not anchored):
                raise ValueError(f"Stale or invalid review {uid}")
        accepted = f["covered"] and decision is True
        results[uid] = dict(id=uid, qid=row["qid"], match=f["match"], support=f["support"],
                            risk=f["risk"], previous=f["covered"], decision=decision,
                            anchored=anchored, unanchored=anchored is False,
                            accepted=accepted, covered=accepted and anchored is True)
    return results
