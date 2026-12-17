"""Post-hoc semantic coverage of the W7 Demo runs. Separate from v2 and generation.

Requires each RUN's sibling RUN.json from w7_eval --quality. The matcher sees
only fully supported sentences without flagged overreach. Excluded sentences
cannot supply evidence or veto a match by contradiction. The transfer controls
test the matcher alone, not the upstream support screen. Neither is calibrated.
"""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import grounded_rank as rank
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from scripts import w7_eval as w7
from scripts.grounded_rank import CachedJudge

QUALITY = "288b626e1c65599c8ec00e61e582aceeafcdf8feadd53058bdc592130ee14195"
TRANSFER = w7.ROOT / "eval/alignment_transfer.jsonl"
TRANSFER_SHA = "25a50466195e6ca553d158d8265a94a8efb24c7c6ba0b7c88d9f6dfd0aa4e5a0"


def inputs(run, report_path):
    """Recompute the no-inference audit before trusting sentence positions or eligibility."""
    report = json.loads(report_path.read_text())
    expected = w7.report(run)
    if (report["protocol"] != dict(expected["protocol"], quality=QUALITY)
            or len(report["questions"]) != len(expected["questions"])):
        raise ValueError(f"Missing or stale W7 quality report: {report_path}")
    answers = {r["metadata"]["info_need_id"]: r for r in read_jsonl(run / "answers.jsonl")}
    questions = {}
    for actual, original in zip(report["questions"], expected["questions"], strict=True):
        qid = original["qid"]
        row = answers[qid]
        if (actual["qid"] != qid or actual["hashes"] != original["hashes"]
                or digest(row) != original["hashes"]["answer"] or not actual["quality"]):
            raise ValueError(f"Unverified W7 inputs for {qid}")
        quality = actual["quality"]
        questions[qid] = eligible(row["sentences"], quality)
    return dict(questions=questions, report_hash=digest(report), protocol=report["protocol"])


def eligible(sentences, quality):
    reviews = quality["sentences"]
    selected = []
    for i, (entry, review) in enumerate(zip(sentences, reviews, strict=True), 1):
        sentence = entry[f"sentence{i}"]
        refs = sentence["supported_citations"]
        links = review["contributes"]
        if (type(review["sentence"]) is not int or review["sentence"] != i
                or review["support"] not in w7.LABELS or type(review["overreach"]) is not bool
                or set(links) != {"r" + ref for ref in refs}
                or any(type(v) is not bool for v in links.values())
                or (review["support"] in ("full", "partial") and not any(links.values()))):
            raise ValueError(f"Invalid citation review for sentence {i}")
        if review["support"] == "full" and not review["overreach"]:
            selected.append(dict(sentence=i, text=sentence["text"],
                                 citations=[ref for ref in refs if links["r" + ref]]))
    counts = dict(sentences=len(reviews), overreach=sum(s["overreach"] for s in reviews),
                  citation_links=sum(len(s["contributes"]) for s in reviews),
                  noncontributing_links=sum(not v for s in reviews for v in s["contributes"].values()),
                  **{label: sum(s["support"] == label for s in reviews) for label in w7.LABELS})
    if any(quality["counts"][k] != value for k, value in counts.items()):
        raise ValueError("Inconsistent W7 quality counts")
    return selected


def decide(ask, texts, target):
    result = ask(rank.passage_input(texts, target))
    ids = result["ids"]
    if (type(result["supported"]) is not bool or not isinstance(ids, list)
            or not all(type(i) is int and 1 <= i <= len(texts) for i in ids)
            or (result["supported"] and not ids) or not rank.strings([result["reason"]])):
        raise ValueError("Invalid cached semantic decision")
    return result


def match(ask, ident, sentences, target):
    result = decide(ask, [s["text"] for s in sentences], target)
    evidence = [sentences[i - 1] for i in result["ids"]] if result["supported"] else []
    return dict(id=ident, hit=result["supported"], key=result["key"], reason=result["reason"],
                sentences=[s["sentence"] for s in evidence], evidence=evidence)


def coverage(targets, verified):
    return w7.coverage({t["id"] for t in targets}, {t["id"] for t in targets if t["hit"]}, verified)


def assess(source, gold, verified, ask, pool):
    def one(pair):
        qid, target = pair
        return match(ask, w7.fact_id(qid, target["id"]), source["questions"][qid], target["text"])

    targets = list(pool.map(one, [(g["qid"], n) for g in gold for n in g["nuggets"]]))
    by_id = {t["id"]: t for t in targets}
    questions = []
    for g in gold:
        qid = g["qid"]
        items = [by_id[w7.fact_id(qid, n["id"])] for n in g["nuggets"]]
        questions.append(dict(qid=qid, eligible=[s["sentence"] for s in source["questions"][qid]],
                              coverage=coverage(items, verified), targets=items))
    return dict(coverage=coverage(targets, verified), questions=questions,
                report_hash=source["report_hash"], inputs=source["protocol"])


def controls(ask, pool):
    if hashlib.sha256(TRANSFER.read_bytes()).hexdigest() != TRANSFER_SHA:
        raise ValueError("Changed transfer controls")

    def one(row):
        result = decide(ask, row["sentences"], row["nugget"])
        return dict(id=row["pair_id"], category=row["category"], expected=row["expected"],
                    decision=result["supported"], key=result["key"], reason=result["reason"])

    rows = list(pool.map(one, read_jsonl(TRANSFER)))
    return dict(rows=rows, sha256=TRANSFER_SHA,
                **{name: sum(r["expected"] == expected and r["decision"] == decision for r in rows)
                   for name, expected, decision in (("tp", True, True), ("fp", False, True),
                                                    ("tn", False, False), ("fn", True, False))})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("runs", nargs="+", type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--baseline", nargs=2, type=Path, metavar=("RUN", "QUALITY_JSON"))
    p.add_argument("--judge", type=Path, default=w7.ROOT / "configs/judge_v2.toml")
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    cfg = load_config(args.judge)
    if (cfg.get("version") != 2 or digest([Path(w7.__file__).read_text(), cfg["llm"]]) != QUALITY
            or rank.PROTOCOL != "b5a1603b43d62717" or rank.RETRY_PROTOCOL != "633a0a696d062354"):
        p.error("Use the frozen W7 quality and semantic protocols and Qwen3 configuration")
    runs = [(run, run.with_name(run.name + ".json")) for run in args.runs]
    if args.baseline:
        runs.append(tuple(args.baseline))
    names = [path.stem for _, path in runs]
    if len(set(names)) != len(names) or "controls" in names or any(
            (args.out / path.name).resolve() == path.resolve() for _, path in runs):
        p.error("Use distinct run names and a separate output directory")
    gold, verified = w7.frozen_targets()
    sources = {path.stem: inputs(run, path) for run, path in runs}
    protocol = dict(model=w7.MODEL, semantic=rank.PROTOCOL, retry=rank.RETRY_PROTOCOL, quality=QUALITY,
                    script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), calibrated=False)
    ask = CachedJudge(cfg["llm"], args.out / "cache")

    def save(name, result):
        (args.out / (name + ".json")).write_text(json.dumps(dict(protocol=protocol, **result),
                                                           ensure_ascii=False, indent=2) + "\n")
        print(name, result.get("coverage") or {k: result[k] for k in ("tp", "fp", "tn", "fn")}, flush=True)

    with ThreadPoolExecutor(args.workers) as pool:
        save("controls", controls(ask, pool))
        for name, source in sources.items():
            save(name, assess(source, gold, verified, ask, pool))


if __name__ == "__main__":
    main()
