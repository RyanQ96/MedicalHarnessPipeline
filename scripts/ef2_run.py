"""Fresh paired retrieval and claim checks. Inputs contain only questions."""
from argparse import ArgumentParser
from copy import copy, deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import patch

from medharness import adaptive
from medharness.pipeline import Harness, State
from scripts.ef_run import audit_reconcile, finish, mounted_config
from scripts.w9_run import questions
from scripts.w13_controls import batch, checked_save, preflight
from scripts.w14_run import share_checks


ARMS = "ACWD"


def variants(cfg):
    plain = dict(cfg, draft_ablation="C")
    result = dict(A=cfg, C=plain)
    for arm, policy in (("W", "relevance"), ("D", "requirements")):
        result[arm] = dict(plain, expansion=dict(cfg["expansion"], retention=policy))
    return result


def check_window(state, arm):
    start = next(i for i, e in enumerate(state.events) if e["stage"] == "expand")
    if sum(e["stage"] == "compose" for e in state.events[:start]) != int(arm == "A"):
        raise ValueError("Unexpected early composition count")
    window, = [e for e in state.events if e["stage"] == "select" and "retained" in e]
    if len(window["spans"]) > 36:
        raise ValueError("Line budget exceeded")
    if arm in "WD":
        if (window["retained"] != [r["sid"] for r in window["retention_plan"]["choices"]]
                or not set(window["retained"]) <= set(state.events[2]["spans"])
                or not set(window["retained"]) <= set(window["spans"])):
            raise ValueError("Retention does not match the recorded evidence")
    return len(window["retained"])


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True)
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--sha256", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if sha256(args.questions.read_bytes()).hexdigest() != args.sha256:
        raise ValueError("Question input changed")
    inputs = questions(args.questions)
    if [x[0] for x in inputs] != [f"EF2_EXT_{i:02}" for i in range(1, 7)]:
        raise ValueError("Expected six fresh cases")
    configs = variants(mounted_config(args.repo))
    preflight(configs["A"])
    base = Harness(configs["A"])

    def paired(item):
        qid, question = item
        initial = State(qid, question)
        base.plan(initial)
        base.retrieve(initial, initial.plan["queries"] + [question], tag="initial")
        base.select(initial)
        rows, budget = {}, {}
        k = inputs.index(item) % len(ARMS)
        for a in ARMS[k:] + ARMS[:k]:
            h = copy(base)
            h.cfg = configs[a]
            s = deepcopy(initial)
            meta = finish(h, s, "A" if a == "A" else "C", fresh=True)
            budget[a] = check_window(s, a)
            rows[a] = checked_save(args.out / a, s, h.cfg)
            (args.out / a / (qid + ".audit.json")).write_text(json.dumps(meta))
            print("Saved", qid, a, budget[a], len(s.answer), flush=True)
        if budget["W"] != budget["D"]:
            raise ValueError("Unequal protected-line budgets")
        return rows

    with patch.object(adaptive, "reconcile", audit_reconcile), share_checks(include_compose=True) as counts:
        batch(args, inputs, configs, paired)
    (args.out / "cache.json").write_text(json.dumps(counts))


if __name__ == "__main__":
    main()
