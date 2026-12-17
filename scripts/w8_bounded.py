"""Separate v2 diagnostic. Constrain the citation ID array to the size and range of this prompt."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path

from medharness import evaluate, strict
from medharness.cli import load_config


def bounded_schema(n):
    if type(n) is not int or n < 1:
        raise ValueError("Empty or invalid excerpt count")
    schema = deepcopy(strict.SUPPORT_SCHEMA)
    schema["properties"]["sources"].update(maxItems=n, items={"type": "integer", "enum": list(range(1, n+1))})
    return schema


class BoundedJudge(evaluate.Judge):
    def __init__(self, cfg):
        super().__init__(cfg)
        if self.version != 2:
            raise ValueError("Expected v2")
        self.fingerprint = evaluate.digest(["bounded-v1", self.fingerprint, bounded_schema(3)])[:16]

    def ask(self, prompt, schema, max_tokens=4096):
        if schema == strict.SUPPORT_SCHEMA:
            prefix = strict.SUPPORT.format(data="")
            if not prompt.startswith(prefix):
                raise ValueError("Changed support prompt")
            sources = json.loads(prompt[len(prefix):])["excerpts"]
            n = len(sources)
            if set(sources) != {str(i+1) for i in range(n)}:
                raise ValueError("Expected contiguous reference numbers")
            schema = bounded_schema(n)
        return super().ask(prompt, schema, max_tokens)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("runs", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--gold", type=Path, required=True)
    p.add_argument("--workers", type=int, default=8)
    args = p.parse_args()
    if len({run.name for run in args.runs}) != len(args.runs):
        p.error("Use distinct run names")
    inputs = evaluate.read_jsonl(args.gold)
    gold = {g["qid"]: g for g in inputs}
    if not gold or len(gold) != len(inputs):
        raise ValueError("Missing or duplicate targets")
    judge = BoundedJudge(load_config("configs/judge_v2.toml"))
    args.out.mkdir(parents=True, exist_ok=True)

    def one(row):
        qid = row["metadata"]["info_need_id"]
        result = judge.judge(row, gold[qid])
        return dict(qid=qid, key=evaluate.digest([judge.fingerprint, row, gold[qid]]), **result)

    with ThreadPoolExecutor(args.workers) as pool:
        for run in args.runs:
            if args.out.resolve() in (run.resolve(), run.parent.resolve()):
                p.error("Use a separate diagnostic directory")
            rows = evaluate.read_jsonl(run / "answers.jsonl")
            if len(rows) != len(gold) or set(gold) != {r["metadata"]["info_need_id"] for r in rows}:
                raise ValueError("Question IDs differ")
            questions = list(pool.map(one, rows))
            count = sum(q["counts"]["covered"] for q in questions)
            report = dict(protocol=judge.fingerprint, model=judge.model, covered=count, questions=questions)
            (args.out / (run.name + ".json")).write_text(json.dumps(report, indent=2))
            print(run.name, count, flush=True)


if __name__ == "__main__":
    main()
