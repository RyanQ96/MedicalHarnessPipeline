"""Run a second eligibility check only on the frozen additions."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from medharness import reconsider as rc
from medharness.cli import load_config
from medharness.pipeline import State
from scripts.w14_run import share_checks


def apply(root, path, h):
    r = json.loads(path.read_text())
    source = root / "previous" / "run" / r["base"] / "traces" / (r["id"]+".json")
    raw = source.read_bytes()
    if hashlib.sha256(raw).hexdigest() != r["sha256"]:
        raise ValueError("Source changed")
    t = json.loads(raw)
    result = {}
    for action, a in r["actions"].items():
        s = State(**{k: t[k] for k in State.__dataclass_fields__})
        s.events = []
        extra = [x["row"] for x in a["additions"]]
        s.answer = t["answer"] + extra
        rc.filter_additions(h, s, t["answer"], t["evidence"])
        if any(e.get("error") and e["error"] != "incomplete" for e in s.events):
            raise RuntimeError("Failed confirmation")
        result[action] = dict(keep=[x in s.answer for x in extra], events=s.events)
    return path.name, result


if __name__ == "__main__":
    root = Path(sys.argv[1])
    h = SimpleNamespace(cfg=load_config("configs/w15_candidate.toml"))
    with share_checks(), ThreadPoolExecutor(5) as pool:
        results = dict(pool.map(lambda p: apply(root, p, h), sorted((root/"replay").glob("*.json"))))
    with (root/"limits.json").open("x") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    for name, actions in results.items():
        for k, outcome in actions.items():
            if outcome["keep"]:
                print(name, k, outcome["keep"])
