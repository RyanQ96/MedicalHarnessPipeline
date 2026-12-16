"""Small blinded review batches for local judge diagnostics.

Reviewers see a claim and either a reference fact (does the claim express the
whole fact?) or just its submitted excerpts (do they support the whole claim?).
Fill decision with true or false, leaving null for abstentions. Keep the key
separate. Its sentence and claim_index refer to the answer and v2 cache,
respectively, both 1-based. Check v2 input hashes when present and discard
stale v1 comparisons. Legacy rows without hashes rely on the caller for
alignment. With a paired judge, reapply v1 to the v2 split. Only v2 claims are sampled, so omissions need separate review.

Sampling favors disagreements and limits repeat work. These batches cannot
estimate population accuracy or replace independent calibration data.
"""
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from .evaluate import PROMPTS, digest
from .pilot import load


def _normalize(text):
    # Preserve case, punctuation, numbers and signs in biomedical names.
    return " ".join(text.split())


def _v1_claims(path, answer, gold):
    if not path.exists():
        return []
    cached = json.loads(path.read_text())
    if "key" in cached:
        # Reconstruct the legacy rubric before comparing the old cache key.
        original = {k: v for k, v in gold.items() if k not in ("gold_status", "out_of_corpus_pmids")}
        original["nuggets"] = [{k: v for k, v in n.items() if k != "key_elements"} for n in gold["nuggets"]]
        if cached["key"] != digest([answer, original, cached.get("judge"), PROMPTS]):
            return []
    return cached["claims"]


def _candidates(run, answer, gold, paired_judge=None):
    qid = gold["qid"]
    path = run / "judge_v2" / f"{qid}.json"
    cached = json.loads(path.read_text())
    for field, source in (("answer_hash", answer), ("gold_hash", gold)):
        if field in cached and cached[field] != digest(source):
            raise ValueError(f"Stale {field} in {path}. Re-score this run with judge v2.")
    old = defaultdict(list)
    if paired_judge is None:
        previous = _v1_claims(run / "judge" / f"{qid}.json", answer, gold)
    else:
        split = [dict(text=c["text"], sentence=c["sentence"]) for c in cached["claims"]]
        if not split:
            return
        sents = [next(iter(s.values())) for s in answer["sentences"]]
        citations = {str(r["reference_id"]): r for r in answer["references"]}
        previous, _ = paired_judge.assess_v1(split, sents, citations, gold, paired=True)
    for c in previous:
        old[c["sentence"], _normalize(c["text"])].append(c)
    refs = {str(r["reference_id"]): r["ref_excerpt"] for r in answer["references"]}
    for i, c in enumerate(cached["claims"], 1):
        sentence, text = c["sentence"], _normalize(c["text"])
        if not 1 <= sentence <= len(answer["sentences"]) or not text:
            raise ValueError(f"Invalid claim {i} in {run} / {qid}")
        aligned = old[sentence, text]
        prior = aligned[0] if len(aligned) == 1 else None
        public = dict(question=gold["question"], claim=c["text"], decision=None)
        private = dict(run=str(run), qid=qid, sentence=sentence, claim_index=i)
        if paired_judge is not None:
            private.update(comparison="v1_on_v2_split", judge=paired_judge.model)
        for n in gold["nuggets"]:
            nid = n["id"]
            v1 = None if prior is None or prior["nuggets"] is None else nid in prior["nuggets"]
            recheck = any(gap.startswith("recheck:") for gap in c.get("missing", {}).get(nid, []))
            yield (dict(public, task="match", nugget=n["text"]),
                   dict(private, task="match", nugget_id=nid, v1=v1, v2=nid in c["nuggets"], recheck=recheck))

        entry = next(iter(answer["sentences"][sentence - 1].values()))
        excerpts = [refs.get(str(r), "") for r in entry["supported_citations"]]
        # Missing and dangling citations are structural checks, not expert work.
        if excerpts and all(e.strip() for e in excerpts):
            yield (dict(public, task="support", excerpts=excerpts),
                   dict(private, task="support", nugget_id=None,
                        v1=None if prior is None else prior["supported"], v2=c["supported"]))


def build_queue(run_dirs, gold_path, limit=12, seed=0, paired_judge=None):
    """Return aligned (blinded rows, private keys), reproducible for fixed inputs.

    Prefer one v2-positive match and one disagreement flagged by the second
    pass. Aim for two disagreements per audit, balancing tasks, questions and
    audit decisions. A missing or ambiguous v1 match counts as v2-only.
    A normalized claim is reviewed at most once per question across all runs.
    """
    if limit < 0:
        raise ValueError("Review limit must be nonnegative")
    gold = {g["qid"]: g for g in load(gold_path)}
    pool = []
    for run in sorted(set(map(Path, run_dirs))):
        for answer in load(run / "answers.jsonl"):
            g = gold.get(answer["metadata"]["info_need_id"])
            if g is None:
                continue
            for row, key in _candidates(run, answer, g, paired_judge):
                if key["v1"] is None:
                    key["reason"] = "v2_only"
                else:
                    key["reason"] = "agreement" if key["v1"] == key["v2"] else "disagreement"
                pool.append(((g["qid"], _normalize(row["claim"])), row, key))

    rng = random.Random(seed)
    rng.shuffle(pool)  # break ties within strata
    questions, tasks, audits = Counter(), Counter(), Counter()
    chosen = []
    need_recheck = True
    while pool and len(chosen) < limit:
        want_audit = audits.total() < (len(chosen) + 1) // 3

        def priority(item):
            _, _, k = item
            audit = k["reason"] != "disagreement"
            positive = not chosen and k["task"] == "match" and k["v2"]
            challenge = need_recheck and not audit and k.get("recheck", False)
            return (not positive, not challenge, audit != want_audit, k["v1"] is None,
                    audits[k["v2"]] if audit else 0,
                    questions[k["qid"]], tasks[audit, k["task"]])

        claim, row, key = min(pool, key=priority)
        pool = [item for item in pool if item[0] != claim]
        questions[key["qid"]] += 1
        audit = key["reason"] != "disagreement"
        tasks[audit, key["task"]] += 1
        if audit:
            audits[key["v2"]] += 1
        elif key.get("recheck"):
            need_recheck = False
        item_id = digest([key["qid"], row])[:20]
        chosen.append((dict(row, id=item_id), dict(key, id=item_id)))
    rng.shuffle(chosen)  # hide which positions were reserved for audits
    return [r for r, _ in chosen], [k for _, k in chosen]
