"""Read-only diagnostics for a scored v2 run. No partial credit is added to the score."""
import json
import re
from pathlib import Path

from . import evaluate, export
from .corpus import sentences
from .intervals import check


def source_stage(fact, trace):
    """First loss of the *specific* reference excerpt, allowing multiple adjacent sentences.

    Alternative articles can support the same fact. Do not use this as a correctness test.
    """
    if not fact.get("source_span") or not fact.get("source_pmid"):
        return None
    key = fact["source_pmid"]
    if key not in trace["docs"]:
        return "retrieval"
    event = next(e for e in reversed(trace["events"]) if e["stage"] == "select")
    if key not in event["pool"]:
        return "pool"
    parts = sentences(fact["source_span"])

    def contains(ids):
        texts = [trace["spans"][i]["text"] for i in ids if trace["spans"][i]["key"] == key]
        return all(any(part in text for text in texts) for part in parts)

    if not contains(trace["evidence"]):
        return "selection"
    if not contains([sid for a in trace["answer"] for sid in a["spans"]]):
        return "citation"
    return "cited"


def match_stage(fact, claims):
    """Keep CI omissions, failed rechecks and support failures visible without changing v2."""
    nid = fact["id"]
    intervals = {f"e{i}" for i, e in enumerate(fact["key_elements"], 1)
                 if re.match(r"^\d+% (CI|confidence interval)\b", e, re.I)}
    pairs = [(c["supported"], c["missing"][nid]) for c in claims]
    if any(supported and not gaps for supported, gaps in pairs):
        return "covered"
    if any(not gaps for _, gaps in pairs):
        return "unsupported"
    if any(ok and any(k.startswith("recheck:") for k in gaps) for ok, gaps in pairs):
        return "recheck"
    for ok, gaps in pairs:
        missing = {k for k in gaps if re.fullmatch(r"e\d+", k)}
        if ok and not missing:
            return "entailment"
    if any(ok and set(gaps) - {"entails"} <= intervals for ok, gaps in pairs):
        return "interval"
    return "other"


def split_changes(answer, claims):
    """Flag possible losses or additions at the claim splitter, including broken decimals.

    Compare magnitudes within a sentence. Signs, units, word numerals and semantic
    equivalence still need review. A flag does not imply the writer made an error.
    """
    def numbers(text):
        return set(re.findall(r"\d+(?:\.\d+)?", text))

    changes = []
    for i, sentence in enumerate(answer, 1):
        before = numbers(sentence["text"])
        after = numbers(" ".join(c["text"] for c in claims if c["sentence"] == i))
        if before != after:
            changes.append(dict(sentence=i, omitted=sorted(before - after), added=sorted(after - before)))
    return changes


def diagnose(run, gold):
    run = Path(run)
    references = {g["qid"]: g for g in evaluate.read_jsonl(gold)}
    rows = evaluate.read_jsonl(run / "answers.jsonl")
    if export.audit(rows)["warnings"] or not rows:
        raise ValueError("Expected a nonempty run that passes the submission audit")
    for row in rows:
        qid = row["metadata"]["info_need_id"]
        g = references[qid]
        t = json.loads((run / "traces" / f"{qid}.json").read_text())
        result = json.loads((run / "judge_v2" / f"{qid}.json").read_text())
        if result["answer_hash"] != evaluate.digest(row) or result["gold_hash"] != evaluate.digest(g):
            raise ValueError(f"Stale v2 judgment for {qid}")
        if (t["verbatim_issues"] or not t["answer"] or t["qid"] != qid or t["question"] != g["question"]
                or [a["text"] for a in t["answer"]] != [next(iter(s.values()))["text"] for s in row["sentences"]]):
            raise ValueError(f"Missing, stale or invalid trace for {qid}")
        claims = result["claims"]
        facts = [dict(id=f["id"], source=source_stage(f, t), match=match_stage(f, claims)) for f in g["nuggets"]]
        intervals = []
        for i, a in enumerate(t["answer"], 1):
            _, issues = check(a["text"], [t["spans"][sid]["text"] for sid in a["spans"]])
            intervals.extend(dict(sentence=i, interval=u["interval"], problem=u["problem"]) for u in issues)
        yield dict(qid=qid, claims=len(claims), supported=sum(c["supported"] for c in claims), intervals=intervals,
                   split_changes=split_changes(t["answer"], claims), facts=facts)
