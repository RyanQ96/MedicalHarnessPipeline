"""W16 baseline and two late controls. Save the exact state before the first composition."""
import json
from pathlib import Path

from medharness import condition_graph, reconsider
from medharness.cli import load_config
from medharness.pipeline import Harness, State
from scripts.w9_run import questions
from scripts.w13_controls import arguments, batch, checked_save, preflight
from scripts.w14_run import rewrite, share_checks
from scripts.w15_replay import fork


def prepare(h, item):
    s = State(*item)
    h.plan(s)
    h.retrieve(s, s.plan["queries"] + [s.question], tag="initial")
    h.select(s)
    return s


def generate(h, s):
    if h.cfg["policy"]["max_rounds"] != 0:
        raise ValueError("Unexpected acquisition policy")
    h.compose(s)
    for n in (1, 2):
        rewrite(h, s, n, False)
    h.finish_initial(*h.from_draft(s))
    reconsider.run(h, s)
    return s


def main():
    args = arguments()
    cfg = load_config("configs/w15_recheck.toml")
    preflight(cfg)
    h = Harness(cfg)
    shared = args.out / "input"
    shared.mkdir(parents=True, exist_ok=False)
    configs = {"A": dict(cfg, early_recompositions=2)}
    for arm in "CD":
        configs[arm] = dict(cfg, condition_graph=dict(view=arm, early_recompositions=2))

    def one(item):
        s = prepare(h, item)
        (shared / (s.qid+".json")).write_text(json.dumps(s.to_json(), ensure_ascii=False))
        generate(h, s)
        rows = {"A": checked_save(args.out / "A", s, cfg)}
        for a in ("CD" if int(s.qid[-2:]) % 2 else "DC"):
            branch = fork(s)
            condition_graph.update(h, branch, a)
            rows[a] = checked_save(args.out / a, branch, configs[a])
        print("Saved", s.qid, flush=True)
        return rows

    with share_checks():
        batch(args, questions(args.questions), configs, one)


if __name__ == "__main__":
    main()
