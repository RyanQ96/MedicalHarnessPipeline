"""Score the paired offline experiment with the unchanged v2 prompts. Freeze repeated decisions."""
import argparse
import copy
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from medharness import evaluate
from medharness.cli import load_config


class PairedJudge(evaluate.Judge):
    """Identical requests share decisions even when surrounding answer sentences changed."""

    def __init__(self, cfg):
        super().__init__(cfg)
        self.lock = threading.Lock()
        self.requests = {}

    def ask(self, prompt, schema, max_tokens=4096):
        key = evaluate.digest([prompt, schema, max_tokens])
        with self.lock:
            first = key not in self.requests
            if first:
                self.requests[key] = Future()
            request = self.requests[key]
        if first:
            try:
                request.set_result(super().ask(prompt, schema, max_tokens))
            except Exception as exc:
                request.set_exception(exc)
        return copy.deepcopy(request.result())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--arms", nargs="+", default="A B C D E Araw Arepair F B0 G".split())
    args = p.parse_args()
    cfg = load_config("configs/judge_v2.toml")
    judge = PairedJudge(cfg)
    gold = {g["qid"]: g for g in evaluate.read_jsonl(cfg["gold"])}
    shared = args.root / "shared"
    if len(set(args.arms)) != len(args.arms):
        raise ValueError("Duplicate arm")

    def score(name):
        path = args.root / name
        rows = evaluate.read_jsonl(path / "answers.jsonl")
        if len(rows) != len(gold) or {r["metadata"]["info_need_id"] for r in rows} != gold.keys():
            raise ValueError("Incomplete Demo")
        evaluate.judge_rows(rows, gold, judge, path / "judge_v2", 6, shared)
        result = evaluate.score_run(path, cfg, cfg["gold"], 6, shared)
        print(name, [q["covered"] for q in result["per_question"]], result["empty1"]["macro"]["gnf1"], flush=True)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(score, args.arms))
    print("New unique v2 calls", len(judge.requests))


if __name__ == "__main__":
    main()
