"""Fork the same A trace once per W16 representation, without reading references."""
import hashlib
import json
import random
from types import SimpleNamespace

from medharness import condition_graph
from medharness.cli import load_config
from medharness.llm import LLM
from scripts.w9_run import questions
from scripts.w12_run import load_control
from scripts.w13_controls import arguments, batch, checked_save, preflight
from scripts.w14_run import share_checks
from scripts.w15_replay import fork

ARMS = "RBCD"


def main():
    args = arguments()
    cfg = load_config("configs/w15_recheck.toml")
    meta = json.loads((args.out/"A/manifest.json").read_text())
    if (meta["config"] != dict(cfg, early_recompositions=2)
            or hashlib.sha256(args.questions.read_bytes()).hexdigest() != meta["inputs"]):
        raise ValueError("Mismatched baseline")
    preflight(cfg)
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
    variants = {a: dict(cfg, condition_graph=dict(view=a, early_recompositions=2)) for a in ARMS}

    def one(item):
        state = load_control(args.out/"A", *item)
        arms = list(ARMS)
        random.Random(state.qid).shuffle(arms)
        results = {}
        for a in arms:
            s = fork(state)
            condition_graph.update(h, s, a)
            if any(e.get("error") and e["error"] != "incomplete" for e in s.events[len(state.events):]):
                raise RuntimeError("Incomplete intervention due to a model service failure")
            results[a] = checked_save(args.out/a, s, variants[a])
        print("Saved", state.qid, flush=True)
        return results

    with share_checks() as counts:
        batch(args, questions(args.questions), variants, one)
    (args.out/"cache.json").write_text(json.dumps(counts))


if __name__ == "__main__":
    main()
