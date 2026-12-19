"""Measure W16 offline from the five saved traces per question and two review files.

Both readers must credit a fact. A split is exactly one positive vote. Edits count
text changes against A by sentence position. Each pair is candidate minus control.
The exact two-sided sign test drops tied questions, including equal-size fact swaps.
"""
import argparse
import csv
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import export
from medharness.cli import load_config
from medharness.evaluate import digest
from scripts.w7_eval import LABELS, SUPPORT
from scripts.w8_metrics import fact_id
from scripts.w9_report import sign_test
from scripts.w9_seal import ROOT, nonempty, rows as read_rows
from scripts.w9_support import material
from scripts.w12_report import check_votes, load, summarize

ARMS = "ARBCD"
PAIRS = ("R-A", "B-A", "C-A", "D-A", "B-R", "C-B", "D-C")
QIDS = {f"W16_EXT_{i:02d}" for i in range(1, 13)}


def check_inputs(root, gold, votes, support, cfg):
    if len(gold) != len(QIDS) or {g["qid"] for g in gold} != QIDS:
        raise ValueError("Expected the 12 distinct W16 questions")
    for g in gold:
        if (not nonempty(g["question"]) or [n["id"] for n in g["nuggets"]] != ["n1", "n2", "n3", "n4"]
                or not all(nonempty(n["text"]) for n in g["nuggets"])):
            raise ValueError(f"Invalid W16 targets for {g['qid']}")
    check_votes(gold, votes, ARMS)
    inputs = support["inputs"]
    if set(inputs) != set(ARMS) or support.get("model", cfg["model"]) != cfg["model"]:
        raise ValueError("Unexpected support arms or judge")
    for arm in ARMS:
        files = (root / "run" / arm / "traces").glob("*.json")
        if set(inputs[arm]) != QIDS or {path.stem for path in files} != QIDS:
            raise ValueError(f"Unexpected trace or support question set for {arm}")
    codes = {c for questions in inputs.values() for ids in questions.values() for c in ids}
    if codes != set(support["reviews"]):
        raise ValueError("Missing or extraneous support reviews")
    for review in support["reviews"].values():
        result = review["result"]
        if result.get("support") not in LABELS or type(result.get("overreach")) is not bool:
            raise ValueError("Invalid support verdict")


def articles(trace, sentence):
    keys = set()
    if not nonempty(sentence["text"]) or not isinstance(sentence["spans"], list) or not sentence["spans"]:
        raise ValueError("Empty or uncited sentence")
    for sid in sentence["spans"]:
        span = trace["spans"].get(sid, {})
        key = span.get("key")
        doc = trace["docs"].get(key)
        if (not doc or doc.get("key", key) != key or (doc.get("pmid") and doc["pmid"] != key)
                or span.get("id", sid) != sid or not nonempty(span.get("text"))):
            raise ValueError("Invalid article or cited span")
        keys.add(key)
    return keys


def measure_trace(t, base, g, arm, support, cfg):
    qid = g["qid"]
    if t["qid"] != qid or t["question"] != g["question"] or len(t["answer"]) != len(base["answer"]):
        raise ValueError(f"Question or sentence count changed for {arm}/{qid}")
    usage = [e["usage"] for e in t["events"] if e.get("usage")]
    cost = t["cost"]
    for key in ("prompt", "completion"):
        values = [u[key] for u in usage]
        if any(type(v) is not int or v < 0 for v in values) or sum(values) != cost[key + "_tokens"]:
            raise ValueError(f"Inconsistent token counts for {arm}/{qid}")
    if cost["llm_calls"] != len(usage):
        raise ValueError(f"Inconsistent call count for {arm}/{qid}")

    codes = support["inputs"][arm][qid]
    stats = dict(calls=len(usage), tokens=cost["prompt_tokens"] + cost["completion_tokens"],
                 sentences=len(codes), supported=0, multi_sentences=0, multi_supported=0,
                 overreach=0, edits=0, edited_supported=0)
    for old, new, code in zip(base["answer"], t["answer"], codes, strict=True):
        keys = articles(t, new)
        if keys != articles(base, old) or any(t["docs"][k] != base["docs"][k] for k in keys):
            raise ValueError(f"Changed article attribution for {arm}/{qid}")
        if any(t["spans"][s] != base["spans"][s] for s in new["spans"] if s in base["spans"]):
            raise ValueError(f"Changed source span for {arm}/{qid}")
        multi = len(keys) > 1
        if multi and new != old:
            raise ValueError(f"Changed multi-paper sentence for {arm}/{qid}")
        if digest([cfg, SUPPORT, LABELS, material(t, new)]) != code:
            raise ValueError(f"Stale support inputs for {arm}/{qid}")
        result = support["reviews"][code]["result"]
        full = result["support"] == "full"
        edited = new["text"] != old["text"]
        stats["supported"] += full
        stats["overreach"] += result["overreach"]
        stats["multi_sentences"] += multi
        stats["multi_supported"] += multi and full
        stats["edits"] += edited
        stats["edited_supported"] += edited and full
    if export.verbatim_issues(SimpleNamespace(**t)):
        raise ValueError(f"Non-verbatim citation for {arm}/{qid}")
    stats["changed_questions"] = int(stats["edits"] > 0)
    return stats


def paired(row, name):
    new, base = (row[a] for a in name.split("-"))
    after, before = set(new["credited"]), set(base["credited"])
    gained, lost = after - before, before - after
    return dict(qid=row["qid"], pair=name, both=len(after), base_both=len(before),
                gains=len(gained), lost=len(lost), delta=len(after) - len(before),
                gained_ids=" ".join(sorted(gained)), lost_ids=" ".join(sorted(lost)),
                supported=new["supported"], base_supported=base["supported"],
                tokens=new["tokens"], base_tokens=base["tokens"])


def compare(rows, name, totals):
    changes = [paired(row, name) for row in rows]
    diff = [c["delta"] for c in changes]
    wins, losses = sum(d > 0 for d in diff), sum(d < 0 for d in diff)
    new, base = (totals[a] for a in name.split("-"))
    return dict(wins=wins, ties=diff.count(0), losses=losses, sign_p=sign_test(wins, losses),
                gains=sum(c["gains"] for c in changes), lost=sum(c["lost"] for c in changes),
                delta=sum(diff), leave_one_out=[sum(diff) - max(diff), sum(diff) - min(diff)],
                cost_ratio=new["tokens"] / base["tokens"] if base["tokens"] else None)


def compile_report(root):
    gold = read_rows((root / "locked/gold.jsonl").read_bytes(), "gold")
    votes, support = load(root / "votes.json"), load(root / "support.json")
    cfg = load_config(ROOT / "configs/judge_v2.toml")["llm"]
    check_inputs(root, gold, votes, support, cfg)
    rows = []
    for g in gold:
        qid = g["qid"]
        ids = [fact_id(qid, n["id"]) for n in g["nuggets"]]
        row, seen = dict(qid=qid), {}
        for arm in ARMS:
            t = load(root / "run" / arm / "traces" / f"{qid}.json")
            if arm == "A":
                base = t
            stats = row[arm] = measure_trace(t, base, g, arm, support, cfg)
            labels = [(votes[arm][i]["first"], votes[arm][i]["second"]) for i in ids]
            answer = tuple((s["text"], tuple(s["spans"])) for s in t["answer"])
            if seen.setdefault(answer, labels) != labels or (not answer and any(map(any, labels))):
                raise ValueError(f"Inconsistent votes for identical or empty answers for {arm}/{qid}")
            hits = [i for i, (x, y) in zip(ids, labels, strict=True) if x and y]
            stats.update(facts=len(ids), both=len(hits), credited=hits, split=sum(x != y for x, y in labels),
                         first=sum(x for x, _ in labels), second=sum(y for _, y in labels))
        rows.append(row)
    totals = summarize(rows, ARMS)
    pairs = {name: compare(rows, name, totals) for name in PAIRS}
    return dict(totals=totals, pairs=pairs, rows=rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args(argv).root
    summary = compile_report(root)
    (root / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    with (root / "paired.csv").open("w", newline="") as f:
        records = [paired(row, name) for row in summary["rows"] for name in PAIRS]
        writer = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    print(json.dumps({k: v for k, v in summary.items() if k != "rows"}))


if __name__ == "__main__":
    main()
