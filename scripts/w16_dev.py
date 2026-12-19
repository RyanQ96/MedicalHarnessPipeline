"""Replay the retired W14 cases using a local copy of the B2 traces."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import condition_graph
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w14_run import share_checks


def main():
    root = Path("data/w16")
    cfg = load_config("configs/w15_recheck.toml")
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))

    def one(item):
        number, view = item
        path = root / f"previous/run/B2/traces/W14_EXT_{number:02d}.json"
        trace = json.loads(path.read_text())
        state = State(**{k: trace[k] for k in State.__dataclass_fields__})
        start = len(state.events)
        condition_graph.update(h, state, view)
        data = dict(question=state.question, old=trace["answer"], new=state.answer, events=state.events[start:])
        with (root / f"dev-{number:02d}-{view}.json").open("x") as out:
            json.dump(data, out, ensure_ascii=False)

    with share_checks(), ThreadPoolExecutor(4) as pool:
        list(pool.map(one, [(n, v) for n in (7, 9) for v in "RBCD"]))


if __name__ == "__main__":
    main()
