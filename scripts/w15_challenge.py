"""Component check on single-report cases, with labels kept outside the run command."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import reconsider, scope_synthesis as synth
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w14_run import share_checks


def evaluate(h, case):
    s = State(case["id"], case["question"])
    key = str(case["pmid"])
    s.docs[key] = dict(title=case["title"], year=case["year"])
    lines = list(case["excerpts"])
    if case["title"] not in lines:
        lines.append(case["title"])
    for i, text in enumerate(lines):
        sid = key+"#"+str(i)
        s.spans[sid] = dict(key=key, view="title" if text == case["title"] else "abstract",
                           id=sid, text=text)
    row = dict(text=case["claim"], spans=list(s.spans))
    data = dict(question=s.question, proposals={"C1": dict(
        text=row["text"], reports=[synth.metadata(s, key, {})])})

    def blocked(llm, stage, system, limit):
        out = synth._call(s, llm, stage, system, data, synth._PRUNE_SCHEMA, limit)
        return any(r["id"] == "C1" and r["reason"].strip() for r in out.get("violations", []))

    old = not (blocked(h.llm, "scope_revision", synth._PRUNE, 540)
               and blocked(LLM(**h.cfg["verifier"]), "scope_appeal", synth._REVIEW, 1600))
    result = reconsider.verify(h, s, row)
    result["confirmed_accept"] = result["accept"] and reconsider.confirm(h, s, row)
    if any(e.get("error") and e["error"] != "incomplete" for e in s.events):
        raise RuntimeError([(e["stage"], e["error"]) for e in s.events if e.get("error")])
    return dict(id=case["id"], prior_scope=old, prior_accept=old and result["support"],
                events=s.events, **result)


def read(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    result = {r["id"]: r for r in rows}
    if len(result) != len(rows) or not rows:
        raise ValueError("Invalid case IDs")
    return result


def counts(rows, labels):
    if rows.keys() != labels.keys():
        raise ValueError("Case mismatch")
    out = {}
    metrics = ["prior_scope", "scope", "support", "prior_accept", "accept"]
    if all("confirmed_accept" in r for r in rows.values()):
        metrics.append("confirmed_accept")
    for name in metrics:
        matrix = Counter()
        for i, r in rows.items():
            ref = labels[i]
            truth = ref["scope"] if "scope" in name else ref["support"]
            if "accept" in name:
                truth = ref["scope"] and ref["support"]
            matrix[("T" if r[name] == truth else "F") + ("P" if r[name] else "N")] += 1
        out[name] = dict(matrix)
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("items", type=Path)
    p.add_argument("predictions", type=Path)
    p.add_argument("--score-with", type=Path)
    args = p.parse_args()
    cases = read(args.items)
    checksum = hashlib.sha256(args.items.read_bytes()).hexdigest()
    if args.score_with:
        preds = read(args.predictions)
        if any(r["inputs"] != checksum for r in preds.values()) or cases.keys() != preds.keys():
            raise ValueError("Changed evaluation inputs")
        print(json.dumps(counts(preds, read(args.score_with)), indent=2))
        return
    cfg = load_config("configs/w15_candidate.toml")
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
    with share_checks(), ThreadPoolExecutor(5) as pool:
        results = list(pool.map(lambda x: evaluate(h, x), cases.values()))
    with args.predictions.open("x") as f:
        for r in results:
            print(json.dumps(dict(r, inputs=checksum), ensure_ascii=False), file=f)


if __name__ == "__main__":
    main()
