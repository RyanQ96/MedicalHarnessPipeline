"""Select 30 pairs for a targeted expert review and compare returned decisions.

Run from the repository root with python -m scripts.calibration_panel.
Only the offline HTML belongs with a reviewer. Keep private.json local.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from medharness import calibration
from medharness.evaluate import digest, read_jsonl
from scripts import blind_calibration as form
from scripts.cross_family import frozen


# Cases selected after inspecting the paired W4 answer. Sentence positions start at 1.
DEMO = ((2, 2, [2, 4]), (2, 4, [4]), (4, 1, [5]), (5, 8, [1]), (6, 2, [2]), (6, 4, [1]))
ARMS = ("q3-off", "q4-off", "q4-high")
MODELS = {"q3": "Qwen/Qwen3-30B-A3B-Instruct-2507", "q35": "Qwen/Qwen3.5-35B-A3B",
          "q4": "Qwen/Qwen4-35B-A3B-FP8"}
RUBRIC = digest([calibration.RUBRIC, calibration.SCHEMA])


def index(rows, key=lambda r: r["id"]):
    by_key = {key(r): r for r in rows}
    if len(by_key) != len(rows) or not by_key:
        raise ValueError("Duplicate or missing records")
    return by_key


def demo(answers, gold):
    by_q = index(answers, lambda a: a["metadata"]["info_need_id"])
    refs = index(gold, lambda g: g["qid"])
    for q, n, positions in DEMO:
        qid, nid = f"PMT2_{q}", f"n{n}"
        a, g = by_q[qid], refs[qid]
        if a["metadata"]["info_need"] != g["question"]:
            raise ValueError("Answer and question differ")
        sentences = [a["sentences"][i - 1][f"sentence{i}"] for i in positions]
        excerpts = index(a["references"], lambda r: str(r["reference_id"]))
        key = dict(group="demo", qid=qid, nugget_id=nid, sentences=positions,
                   answer_hash=digest(a), gold_hash=digest(g))
        yield dict(task="match", question=g["question"], nugget=index(g["nuggets"])[nid]["text"],
                   claim="\n".join(s["text"] for s in sentences)), key
        # The two HBV cases separately audit sentences 2 and 4 against their own citations.
        s = sentences[0]
        yield dict(task="support", claim=s["text"],
                   excerpts=[excerpts[str(k)]["ref_excerpt"] for k in s["supported_citations"]]), dict(
                       key, sentences=positions[:1])


def select(cases, pool, predictions, seed=20261216):
    """Keep the six linked cases. Prefer distinct questions, claims and vote patterns."""
    history = index(pool)
    if set(predictions) != set(ARMS) or any(p.keys() != history.keys() for p in predictions.values()):
        raise ValueError("Mismatched prediction sets")
    selected, private = [], {}
    questions, patterns, claims = Counter(), Counter(), set()

    def add(item, key, question):
        uid = digest(["panel-v1", item])[:20]
        if uid in private:
            raise ValueError("Repeated review pair")
        selected.append(form.public_item(dict(item, id=uid)))
        private[uid] = dict(key, task=item["task"])
        if question is not None:
            questions[question] += 1
        claims.add(" ".join(item["claim"].split()))

    for item, key in cases:
        add(item, key, item.get("question"))
    candidates = []
    for uid, row in history.items():
        item = form.public_item(row)
        del item["id"]
        votes = tuple(predictions[arm][uid] for arm in ARMS)
        if not all(type(v) is bool for v in votes):
            raise ValueError("Missing decision")
        group = "agree" if len(set(votes)) == 1 else "disagree"
        candidates.append((item, dict(group=group, source_id=uid, predictions=dict(zip(ARMS, votes))),
                           row["question"], votes, digest([seed, uid])))
    for i in range(9):
        for task in ("match", "support"):
            options = [c for c in candidates if c[0]["task"] == task
                       and " ".join(c[0]["claim"].split()) not in claims]
            if not options:
                raise ValueError("Not enough distinct claims")
            preferred = "disagree" if i < 6 else "agree"
            item, key, question, votes, _ = min(options, key=lambda c: (
                c[1]["group"] != preferred, questions[c[2]], patterns[task, c[3]], c[4]))
            add(item, key, question)
            patterns[task, votes] += 1
    return form.batch(selected), private


def predictions(path, rows, name=""):
    manifest = json.loads(path.with_suffix(".manifest.json").read_text())
    decisions = index(read_jsonl(path))
    tasks = index(rows)
    family, _, effort = name.partition("-")
    settings = manifest["settings"]
    if family in MODELS and (settings.get("model") != MODELS[family] or settings.get("effort") != effort):
        raise ValueError(f"Wrong model or reasoning mode for {name}")
    if (manifest["inputs"] != digest(tasks) or manifest["items"] != len(rows)
            or manifest["protocol"] != RUBRIC or decisions.keys() != tasks.keys()
            or any(r["rubric"] != RUBRIC or r["usage"]["finish"] != "stop"
                   or type(r["decision"]) is not bool for r in decisions.values())):
        raise ValueError(f"Invalid predictions in {path}")
    return {k: r["decision"] for k, r in decisions.items()}, manifest["settings"]


def prepare(root, out):
    history = frozen(root.parent / "w2/calibration", "blind")
    votes, settings = {}, {}
    for arm in ARMS:
        votes[arm], settings[arm] = predictions(root / arm / "blind.jsonl", history, arm)
    answers = read_jsonl(root.parent / "w4/v12/answers.jsonl")
    gold = read_jsonl("eval/demo_gold_v2.jsonl")
    if digest([answers, gold]) != "a833c250afbef106b6d60f9225722bbbb350174e44d9925a48070209b5b5d8cc":
        raise ValueError("W4 source changed. Audit the sentence numbers before making a new panel.")
    cases = demo(answers, gold)
    data, keys = select(cases, history, votes)
    out.mkdir(parents=True, exist_ok=False)
    (out / "blind.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data["items"]))
    mapping = dict(batch_sha256=data["batch_sha256"], private=keys, settings=settings)
    (out / "private.json").write_text(json.dumps(mapping, indent=2))
    print(data["batch_sha256"], Counter((k["task"], k["group"]) for k in keys.values()))


def metrics(rows, votes):
    """Report agreement on answered pairs only. Pending and unsure never imply a negative."""
    counts = Counter()
    for a in rows:
        prediction = votes.get(a["id"])
        if prediction is None:
            counts["unavailable"] += 1
        elif type(prediction) is not bool:
            raise ValueError("Invalid prediction")
        elif not a["reviewed"]:
            counts["pending"] += 1
        elif a["decision"] is None:
            counts["unsure"] += 1
        elif a["decision"]:
            counts["tp" if prediction else "fn"] += 1
        else:
            counts["fp" if prediction else "tn"] += 1
    n = sum(counts[k] for k in ("tp", "tn", "fp", "fn"))
    result = {k: counts[k] for k in ("tp", "tn", "fp", "fn", "unsure", "pending", "unavailable")}
    return dict(result, n=n, accuracy=(counts["tp"] + counts["tn"]) / n if n else None)


def summarize(data, mapping, answers, votes):
    counts = form.check(data, answers)
    private = mapping["private"]
    items = index(data["items"])
    if (mapping["batch_sha256"] != data["batch_sha256"] or items.keys() != private.keys()
            or any(k["task"] != items[uid]["task"] or k["group"] not in ("demo", "agree", "disagree")
                   for uid, k in private.items())):
        raise ValueError("Private key does not match review batch")
    groups = {}
    for task in ("match", "support"):
        subset = [a for a in answers if a["task"] == task]
        groups[task] = {"all": subset}
        for group in ("demo", "disagree", "agree"):
            groups[task][group] = [a for a in subset if private[a["id"]]["group"] == group]
    scores = {name: {task: {group: metrics(rows, pred) for group, rows in strata.items()}
                     for task, strata in groups.items()} for name, pred in votes.items()}
    return dict(counts=counts, scores=scores)


def report(panel, reviews, paths):
    rows = read_jsonl(panel / "blind.jsonl")
    data = form.batch(rows)
    mapping = json.loads((panel / "private.json").read_text())
    votes, settings = {}, {}
    for value in paths:
        name, _, path = value.partition("=")
        if not name or not path or name in votes:
            raise ValueError("Use distinct --prediction NAME=PATH arguments")
        votes[name], settings[name] = predictions(Path(path), rows, name)
    if not paths:
        # The 12 W4 pairs do not share the inputs of a v3 whole-answer judgment.
        settings = mapping["settings"]
        for name in ARMS:
            votes[name] = {uid: k["predictions"][name] for uid, k in mapping["private"].items()
                           if k["group"] != "demo"}
    return dict(batch_sha256=data["batch_sha256"], settings=settings,
                prediction_source="panel replays" if paths else "W2 selection votes only",
                interpretation=("Selected cases and controls. Agreement with each review applies only "
                                "to these pairs. Reviewers are reported in input order without pooling."),
                reviews=[summarize(data, mapping, read_jsonl(r), votes) for r in reviews])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, default=Path("data/w45/panel"))
    parser.add_argument("--root", type=Path, default=Path("data/w45"), help="Source of the selection runs")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true", help="Create a new panel directory")
    mode.add_argument("--review", type=Path, nargs="+", help="One complete JSONL export per reviewer")
    parser.add_argument("--prediction", action="append", default=[], metavar="NAME=PATH",
                        help="Panel benchmark JSONL with adjacent manifest. Repeat for each model.")
    args = parser.parse_args()
    if args.prepare:
        if args.prediction:
            parser.error("--prediction requires --review")
        prepare(args.root, args.panel)
    else:
        print(json.dumps(report(args.panel, args.review, args.prediction), indent=2))


if __name__ == "__main__":
    main()
