"""Compare selectors using one realized outcome per available action on each frozen state."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import export, reconsider as rc
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w14_run import share_checks
from scripts.w9_support import material


def fork(state):
    s = copy(state)
    s.events = list(state.events)
    s.answer = list(state.answer)
    s.evidence = list(state.evidence)
    return s


def replay(h, path):
    raw = path.read_bytes()
    trace = json.loads(raw)
    state = State(**{k: trace[k] for k in State.__dataclass_fields__})
    obs = rc.menu(h, state)
    judge = fork(state)
    choices = {m: rc.choose(h, judge, obs, m) for m in ("rule", "model")}
    mark = len(state.events)
    actions = {}
    for action in obs["available"]:
        s = fork(state)
        rc.execute(h, s, obs, action)
        if s.answer[:len(state.answer)] != state.answer or export.verbatim_issues(s):
            raise ValueError("Replaced an existing sentence or invalid citation")
        additions = s.answer[len(state.answer):]
        actions[action] = dict(events=s.events[mark:], additions=[
            dict(row=a, audit=material(trace, a), pmid=s.docs[s.spans[a["spans"][0]]["key"]].get("pmid"))
            for a in additions])
    events = judge.events[mark:]
    for e in events + [ev for a in actions.values() for ev in a["events"]]:
        if e.get("error") and e["error"] != "incomplete":
            raise RuntimeError(f"{path} {e['stage']} {e['error']}")
    return dict(id=state.qid, base=path.parents[1].name, sha256=hashlib.sha256(raw).hexdigest(),
                choices=choices, events=events, actions=actions)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    cfg = load_config("configs/w15_candidate.toml")
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
    paths = [p for a in ("A", "B2", "C1") for p in sorted((args.root/a/"traces").glob("*.json"))]
    if len(paths) != 54:
        raise ValueError("Expected 3 x 18 upstream states")
    args.out.mkdir(parents=True, exist_ok=False)

    def one(path):
        row = replay(h, path)
        (args.out / (row["base"]+"-"+row["id"]+".json")).write_text(json.dumps(row, ensure_ascii=False))
        print(row["base"], row["id"], row["choices"], flush=True)

    with share_checks() as counts, ThreadPoolExecutor(args.workers) as pool:
        list(pool.map(one, paths))
    print(counts)


if __name__ == "__main__":
    main()
