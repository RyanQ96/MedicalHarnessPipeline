"""Run one bounded, cached-upstream selection comparison and one stability repeat."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

from medharness import hybrid_preserve as policy
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w13_controls import preflight


def load(source):
    raw = source.read_bytes()
    expected = json.loads((source.parent / "audit.json").read_bytes())
    if sha256(raw).hexdigest() != expected["sha256"]:
        raise ValueError("Input changed")
    paths = [json.loads(row) for row in raw.splitlines()]
    if len(paths) != 36 or len({(r["qid"], r["arm"]) for r in paths}) != 36:
        raise ValueError("Unexpected panel")
    return paths


def one(h, path):
    t = monotonic()
    answer, decision, events = policy.run(h, path)
    seconds = monotonic() - t
    for e in events:
        if e.get("error") and "incomplete" not in str(e["error"]):
            raise RuntimeError(f"Error at {e['stage']}: {e['error']}")
    cost = State("", "", events=events).cost()
    control = path["answer"]
    if cost["llm_calls"] > 5 or len(answer) > path["max_sentences"] or answer[:len(control)] != control:
        raise ValueError("Budget or baseline changed")
    extra = [path["candidates"][decision["cid"]]] if decision["accepted"] else []
    if answer != control + extra:
        raise ValueError("Unexpected mutation")
    return dict(qid=path["qid"], arm=path["arm"], answer=answer, decision=decision,
                cost=cost, seconds=round(seconds, 4), events=events)


def save(root, path, answer, key):
    # Only cited records go to evaluation. No candidate data or selection traces.
    spans = {sid: path["spans"][sid] for row in answer for sid in row["spans"]}
    docs = {sp["key"]: path["docs"][sp["key"]] for sp in spans.values()}
    trace = dict(qid=path["qid"], question=path["question"], answer=answer, spans=spans, docs=docs)
    file = root / (path["arm"] + key) / "traces" / (path["qid"] + ".json")
    with file.open("x") as f:
        json.dump(trace, f, ensure_ascii=False)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("data/hybrid"))
    p.add_argument("--workers", type=int, default=3)
    p.add_argument("--inventory", action="store_true")
    args = p.parse_args()
    paths = load(args.root / "checkpoint/paths.jsonl")
    if args.inventory:
        offered = [policy.inspect(path)[0] for path in paths]
        print(sum(map(bool, offered)), Counter(policy.provenance(r, k) for r, c in zip(paths, offered) for k in c))
        return
    cfg = load_config("configs/w15_recheck.toml")
    preflight(cfg)
    h = SimpleNamespace(llm=LLM(**cfg["llm"]), cfg=cfg)
    root = args.root / "run"
    root.mkdir(exist_ok=False)
    for arm in ("A0", "A1", "C0", "C1"):
        (root / arm / "traces").mkdir(parents=True)
    for run, panel in (("first", paths), ("repeat", paths[::-1])):
        with (root / f"{run}.jsonl").open("x") as out, ThreadPoolExecutor(args.workers) as pool:
            for r, resp in zip(panel, pool.map(lambda path: one(h, path), panel), strict=True):
                if run == "first":
                    save(root, r, r["answer"], "0")
                    save(root, r, resp["answer"], "1")
                print(json.dumps(resp), file=out, flush=True)
        print(f"{run} completed {len(panel)} paths", flush=True)


if __name__ == "__main__":
    main()
