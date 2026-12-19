"""Score frozen W19 verifier outputs offline. W16 Q6 stays outside the panel."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from medharness.cli import load_config
from medharness.evaluate import read_jsonl
from scripts.w7_eval import LABELS
from scripts.w8_blind import build, score
from scripts.w12_report import load, summarize
from scripts.w16_measure import articles, measure_trace
from scripts.w16_notebook import sources
from scripts.w17_measure import stats_for
from scripts.w19_run import ARMS


def panel(folder):
    manifest = load(folder / "manifest.json")
    for name in ("gold.jsonl", "fixed.jsonl", "questions.jsonl"):
        if sha256((folder / name).read_bytes()).hexdigest() != manifest["sha256"][name]:
            raise ValueError(f"Changed W19 input {name}")
    gold = read_jsonl(folder / "gold.jsonl")
    questions = read_jsonl(folder / "questions.jsonl")
    fixed = read_jsonl(folder / "fixed.jsonl")
    if len(gold) != 6:
        raise ValueError("Expected six W19 questions")
    prefix = "W19B" if gold[0]["qid"].startswith("W19B_") else "W19"
    for i, (g, q, f) in enumerate(zip(gold, questions, fixed, strict=True), 1):
        if (not (g["qid"] == f["qid"] == q["info_need_id"] == f"{prefix}_EXT_{i:02d}")
                or g["question"] != q["info_need"] or len(f["items"]) != 2
                or [n["id"] for n in g["nuggets"]] != ["n1", "n2"]):
            raise ValueError(f"Unexpected W19 question or targets at {i}")
    return gold, fixed


def check_traces(root, qids):
    paths = [root / "run" / a / "traces" / f"{qid}.json" for a in "F" + ARMS for qid in qids]
    paths += [root / "regression" / a / "traces/W16_EXT_06.json" for a in "F" + ARMS]
    actual = {str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest() for p in paths}
    expected = {}
    for line in (root / "outputs.sha256").read_text().splitlines():
        digest, name = line.split(maxsplit=1)
        expected[str(Path(*Path(name).parts[-4:]))] = digest
    if actual != expected:
        raise ValueError("Run traces differ from the pre-review hashes")


def support_for(folder, qids, cfg):
    support = load(folder / "support.json")
    inputs = support["inputs"]
    if (support["model"] != cfg["model"] or set(inputs) != set(ARMS)
            or any(set(by_q) != qids for by_q in inputs.values())):
        raise ValueError("Unexpected support model, question or arm")
    codes = {code for arm in inputs.values() for ids in arm.values() for code in ids}
    if codes != set(support["reviews"]):
        raise ValueError("Unexpected support review set")
    for review in support["reviews"].values():
        result = review["result"]
        if result["support"] not in LABELS or type(result["overreach"]) is not bool:
            raise ValueError("Invalid sentence support label")
    return support


def fixed_entry(t):
    for sentence in t["answer"]:
        articles(t, sentence)
    return dict(answer=t["answer"], refs=sources(t, t["answer"], []))


def decisions(t, fixed, stats):
    if (t["docs"] != fixed["docs"]
            or any(t["spans"].get(k) != v for k, v in fixed["spans"].items())):
        raise ValueError(f"Fixed sources changed for {t['qid']}")
    events = t["events"]
    decisions = [e for e in events if e["stage"] == "claim_decision"]
    if ([e["sentence_id"] for e in decisions] != [f"A{i+1}" for i in range(len(fixed["answer"]))]
            or [e["result"] for e in decisions if e["result"]] != t["answer"]):
        raise ValueError(f"Claim decisions do not reproduce {t['qid']}")
    for e, original in zip(decisions, fixed["answer"], strict=True):
        if (e["result"] and articles(t, e["result"]) != articles(fixed, original)):
            raise ValueError(f"Changed report for {t['qid']}/{e['sentence_id']}")
    actions = Counter(e["action"] for e in decisions)
    descriptors = [e for e in events if e["stage"] == "study_descriptor"]
    stats.update(readbacks=sum(e["stage"] == "readback" for e in events),
                 study_descriptors=len(descriptors),
                 usable_descriptors=sum(bool(e["usable"]) for e in descriptors),
                 identity_attempts=sum(e["stage"] == "identity_repair" for e in events),
                 identity=actions["identity"], narrow=actions["narrow"], omit=actions["omit"])
    return {e["sentence_id"]: e["action"] for e in decisions}


def regression(folder, cfg):
    qid = "W16_EXT_06"
    support = support_for(folder, {qid}, cfg)
    fixed = load(folder / "F/traces" / f"{qid}.json")
    if fixed["qid"] != qid or len(fixed["answer"]) != 4:
        raise ValueError("Unexpected regression inputs")
    question = dict(qid=qid, question=fixed["question"])
    arms = {"F": fixed_entry(fixed)}
    for arm in ARMS:
        t = load(folder / arm / "traces" / f"{qid}.json")
        stats = measure_trace(t, t, question, arm, support, cfg)
        for key in ("edits", "edited_supported", "changed_questions"):
            del stats[key]
        stats["empty"] = int(not t["answer"])
        actions = decisions(t, fixed, stats)
        answer = []
        for s, key in zip(t["answer"], support["inputs"][arm][qid], strict=True):
            review = support["reviews"][key]["result"]
            answer.append(dict(s, **{k: review[k] for k in ("support", "reason", "overreach")}))
        arms[arm] = dict(answer=answer, refs=sources(t, answer, []), actions=actions, stats=stats)
    return dict(**question, arms=arms, excluded_from_totals=True)


def compile_report(root, folder):
    gold, fixed = panel(folder)
    qids = {g["qid"] for g in gold}
    check_traces(root, qids)
    runs = {a: root / "run" / a for a in ARMS}
    packets = build(gold, runs, 781342, allow_empty=True)
    if load(root / "key.json") != {i: p[1] for i, p in packets.items()}:
        raise ValueError("Changed masking key")
    for i, (doc, _) in packets.items():
        if doc != load(root / "masked" / f"q{i}.json"):
            raise ValueError(f"Changed masked packet {i}")
    votes = score(gold, packets, load(root / "first.json"), load(root / "second.json"))
    cfg = load_config("configs/judge_v2.toml")["llm"]
    support = support_for(root, qids, cfg)
    rows, questions = [], []
    for i, (g, f) in enumerate(zip(gold, fixed, strict=True), 1):
        qid = g["qid"]
        doc, key = packets[str(i)]
        base = load(root / "run/F/traces" / f"{qid}.json")
        if base["qid"] != qid or base["question"] != g["question"] or base["answer"] != f["items"]:
            raise ValueError(f"Fixed claims changed for {qid}")
        row, arms = dict(qid=qid), {"F": fixed_entry(base)}
        for arm, run in runs.items():
            t = load(run / "traces" / f"{qid}.json")
            ids = next(doc["answers"][alias] for alias, versions in key.items() if arm in versions)
            stats, entry, _ = stats_for(t, t, g, arm, support, cfg, votes, ids)
            if not t["answer"] and any(entry["votes"]):
                raise ValueError(f"Credit for an empty output at {qid}/{arm}")
            entry["actions"] = decisions(t, base, stats)
            row[arm], arms[arm] = stats, entry
        rows.append(row)
        questions.append(dict(id=qid, question=g["question"],
                              targets=[n["text"] for n in g["nuggets"]], arms=arms))
    totals = summarize(rows, ARMS)
    if any(t["facts"] != 12 or t["sentences"] + t["omit"] != 12 for t in totals.values()):
        raise ValueError("Incomplete W19 totals")
    return dict(summary=dict(totals=totals, rows=rows), notebook=dict(questions=questions),
                votes=votes, regression=regression(root / "regression", cfg))


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("data/w19/session"))
    p.add_argument("--inputs", type=Path, default=Path("data/w19/heldout"))
    p.add_argument("--out", type=Path, default=Path("docs/results/w19"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    files = compile_report(args.root, args.inputs)
    if not args.check:
        args.out.mkdir(exist_ok=True, parents=True)
    for name, value in files.items():
        path = args.out / f"{name}.json"
        text = json.dumps(value, ensure_ascii=False, indent=2) + "\n"
        if args.check:
            if path.read_text() != text:
                raise ValueError(f"Stale {path}")
        else:
            path.write_text(text)
    print(json.dumps(files["summary"]["totals"]))
    print(json.dumps({a: files["regression"]["arms"][a]["stats"] for a in ARMS}))


if __name__ == "__main__":
    main()
