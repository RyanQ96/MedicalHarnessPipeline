"""Create anonymous question packets and score two reviews against the original traces.

Use prepare before review and pass only q*.json to readers. Each reader returns
a JSON mapping from question number to one {groups, why} per target. Each group
is a sufficient set of cited sentence IDs in one answer. Never merge answers.
"""
import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from scripts.w7_eval import fact_id, frozen_targets


def packet(gold, answers, rng, *, allow_empty=False):
    texts, sources, entries = {}, {}, {}
    for name, trace in answers.items():
        trace_ids = []
        if trace["qid"] != gold["qid"] or trace["question"] != gold["question"] or (not allow_empty and not trace["answer"]):
            raise ValueError("Question mismatch or empty answer")
        for row in trace["answer"]:
            if not row["spans"]:
                raise ValueError("Uncited answer")
            for sid in row["spans"]:
                excerpt = trace["spans"][sid]["text"]
                if sources.setdefault(sid, excerpt) != excerpt:
                    raise ValueError("Conflicting source text")
            text = row["text"] + " " + " ".join(row["spans"])
            texts[text] = None
            trace_ids.append(text)
        entries[name] = trace_ids
    unique = list(texts)
    rng.shuffle(unique)
    ids = {v: i for i, v in enumerate(unique, 1)}
    clusters = defaultdict(list)
    for name, lines in entries.items():
        clusters[tuple(ids[t] for t in lines)].append(name)
    ordered = list(clusters.items())
    rng.shuffle(ordered)
    if len(ordered) > 26:
        raise ValueError("Use no more than 26 answer clusters per packet")
    mapping = {chr(65+i): names for i, (_, names) in enumerate(ordered)}
    doc = dict(question=gold["question"], targets=[n["text"] for n in gold["nuggets"]],
               answers={k: list(group) for k, (group, _) in zip(mapping, ordered, strict=True)},
               sentences={str(i): v for v, i in ids.items()}, sources=sources)
    return doc, mapping


def memberships(doc, review):
    """One boolean vector per answer alias. Abstaining on a target requires an explicit empty list."""
    result = {k: [] for k in doc["answers"]}
    if not isinstance(review, list) or len(review) != len(doc["targets"]):
        raise ValueError("Wrong number of target decisions")
    for row in review:
        groups = row["groups"]
        if not isinstance(groups, list) or not isinstance(row["why"], str) or not row["why"].strip():
            raise ValueError("Missing groups or rationale")
        for g in groups:
            if (not isinstance(g, list) or not g or not all(type(i) is int and str(i) in doc["sentences"] for i in g)
                    or len(set(g)) != len(g) or not any(set(g) <= set(b) for b in doc["answers"].values())):
                raise ValueError("Invalid or cross-answer bundle")
        for alias, ids in doc["answers"].items():
            result[alias].append(any(set(g) <= set(ids) for g in groups))
    return result


def read_votes(paths):
    reviews = {}
    for path in paths:
        part = json.loads(path.read_text())
        if reviews.keys() & part.keys():
            raise ValueError("Duplicate review")
        reviews.update(part)
    return reviews


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "score"])
    parser.add_argument("runs", nargs="+", type=Path, help="Use the same order in both modes")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--packets", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="Private answer key or scored output")
    parser.add_argument("--first", type=Path, nargs="+")
    parser.add_argument("--second", type=Path, nargs="+")
    args = parser.parse_args()
    if len({r.name for r in args.runs}) != len(args.runs):
        parser.error("Duplicate run name")
    if args.packets.resolve() in args.out.resolve().parents:
        parser.error("Keep answer keys outside the reader directory")
    gold, verified = frozen_targets()
    rng = random.Random(args.seed)
    out = {}
    prepare = args.mode == "prepare"
    if prepare:
        args.packets.mkdir(parents=True, exist_ok=False)
    else:
        if not args.first or not args.second or {p.resolve() for p in args.first} & {p.resolve() for p in args.second}:
            parser.error("Provide two separate reviews")
        votes = [read_votes(paths) for paths in (args.first, args.second)]
        if any(set(v) != {g["qid"].split("_")[-1] for g in gold} for v in votes):
            parser.error("Missing or unexpected questions")
    for g in gold:
        i = g["qid"].split("_")[-1]
        traces = {r.name: json.loads((r / "traces" / (g["qid"] + ".json")).read_text()) for r in args.runs}
        doc, mapping = packet(g, traces, rng)
        path = args.packets / f"q{i}.json"
        if prepare:
            path.write_text(json.dumps(doc, ensure_ascii=False))
            out[i] = mapping
            continue
        if json.loads(path.read_text()) != doc:
            raise ValueError(f"Changed packet, seed, run order or trace for Q{i}")
        a, b = [memberships(doc, v[i]) for v in votes]
        for alias, names in mapping.items():
            for name in names:
                rows = out.setdefault(name, {})
                for target, x, y in zip(g["nuggets"], a[alias], b[alias], strict=True):
                    ident = fact_id(g["qid"], target["id"])
                    rows[ident] = dict(first=x, second=y, both=x and y, verified=ident in verified)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
