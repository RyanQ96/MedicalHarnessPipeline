"""Post hoc repeatability check. No cross-run response cache or selection by score."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import random
import sys
from types import SimpleNamespace

from medharness import condition_graph
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w15_replay import fork


def main(root):
    cfg = load_config("configs/w15_recheck.toml")
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
    baseline = sorted((root/"run/A/traces").glob("*.json"))
    if len(baseline) != 12:
        raise ValueError("Incomplete upstream traces")

    def one(pair):
        path, rep = pair
        trace = json.loads(path.read_text())
        s = State(**{k: trace[k] for k in State.__dataclass_fields__})
        arms = ["C", "D"]
        random.Random(s.qid + str(rep)).shuffle(arms)
        rows = []
        for arm in arms:
            current = fork(s)
            condition_graph.update(h, current, arm)
            events = current.events[len(s.events):]
            if any(e.get("error") and e["error"] != "incomplete" for e in events):
                raise RuntimeError("Repeatability check failed")
            orig = json.loads((root/"run"/arm/"traces"/path.name).read_text())
            rows.append(dict(qid=s.qid, arm=arm, repeat=rep, exact=current.answer == orig["answer"],
                             baseline=current.answer == s.answer, answer=current.answer, events=events))
        return rows

    with ThreadPoolExecutor(6) as pool:
        results = [r for rep in (1, 2) for batch in pool.map(one, [(p, rep) for p in baseline]) for r in batch]
    with (root/"repeat.json").open("x") as f:
        json.dump(results, f, ensure_ascii=False)
    for arm in "CD":
        group = [r for r in results if r["arm"] == arm]
        print(arm, sum(r["exact"] for r in group), len(group),
              [(r["qid"], r["repeat"], r["baseline"]) for r in group if not r["exact"]])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
