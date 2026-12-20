"""One serial comparison of two insertions into a fixed answer. No mutable shared state."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from medharness import adjacent_evidence as task
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.study_binding import ask
from scripts.p1_run import save

ROOT, OUT = Path("data/p2"), Path("docs/results/p2")
POLICIES = ("CAND", "SOURCE")


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def cost(events):
    return {"calls": len(events),
            "tokens": sum(e["usage"]["prompt"] + e["usage"]["completion"] for e in events),
            "model_seconds": round(sum(e["usage"]["seconds"] for e in events), 3)}


class Calls:
    """One pair, one pass. Reuse only equal serialized requests and model settings."""
    def __init__(self, models):
        self.models = models
        self.events = []
        self.physical = {}

    def __call__(self, stage, instruction, payload, schema, limit):
        llm = self.models["verifier" if stage == "check" else "llm"]
        code = digest([vars(llm), stage, instruction, payload, schema, limit])
        if code not in self.physical:
            out, usage, error = ask(llm, instruction, payload, schema, limit)
            if not usage or error not in (None, "incomplete"):
                raise RuntimeError(f"Transport error at {stage} {error}")
            self.physical[code] = dict(stage=stage, sha256=code, response=out, usage=usage, error=error)
        event = deepcopy(self.physical[code])
        self.events.append(event)
        return {} if event["error"] else event["response"]


def one(models, p, order):
    calls = Calls(models)
    menu = task.menus(p)
    gap = task.nominate(p, menu, calls)
    start = list(calls.events)
    results = {}
    for arm in order:
        calls.events = start.copy()
        r = task.decide(p, menu, gap, arm, calls)
        if len(calls.events) > 3 or len(r["answer"]) > p["max_sentences"]:
            raise ValueError("Budget violation")
        results[arm] = dict(r, cost=cost(calls.events), events=calls.events)
    a, b = (results[k]["decision"] for k in POLICIES)
    if b["allowed"][:len(a["allowed"])] != a["allowed"]:
        raise ValueError("Candidate was displaced")
    if len(calls.physical) > 5:
        raise ValueError("Too many calls")
    offered = len(b["allowed"]) - len(a["allowed"])
    flags = dict(menu=bool(menu), additional=any(len(v["original"]) < len(v["options"]) for v in menu.values()),
                 nominated=bool(gap), opportunity=bool(offered), both=bool(a["allowed"] and offered))
    return dict(qid=p["qid"], menu_sha=digest(menu), order=order, gap=gap, flags=flags,
                policies=results, actual=cost(calls.physical.values()))


def paths():
    for line in (OUT / "freeze.sha256").read_text().splitlines():
        expected, name = line.split(maxsplit=1)
        if sha256(Path(name).read_bytes()).hexdigest() != expected:
            raise ValueError("Freeze mismatch " + name)
    items = [json.loads(s) for s in (ROOT / "checkpoint/paths.jsonl").read_text().splitlines()]
    if len(items) != 18 or len({p["qid"] for p in items}) != 18:
        raise ValueError("Panel size changed")
    return items


def main():
    parser = ArgumentParser()
    parser.add_argument("phase", choices=("first", "repeat"))
    args = parser.parse_args()
    panel = paths()
    cfg = load_config("configs/w15_recheck.toml")
    models = {role: LLM(**cfg[role]) for role in ("llm", "verifier")}
    run = ROOT / "run"
    first = args.phase == "first"
    if first:
        run.mkdir(exist_ok=False)
        for arm in ("STOP", *POLICIES):
            (run / arm / "traces").mkdir(parents=True)
    else:
        if (run / "first.sha256").read_text().strip() != sha256((run / "first.jsonl").read_bytes()).hexdigest():
            raise ValueError("First pass changed")
        panel.reverse()
    records = []
    with (run / (args.phase + ".jsonl")).open("x") as out:
        for i, p in enumerate(panel):
            row = one(models, p, POLICIES if i % 2 == 0 else POLICIES[::-1])
            records.append(row)
            if first:
                save(run, "STOP", p, p["answer"])
                for arm in POLICIES:
                    save(run, arm, p, row["policies"][arm]["answer"])
            print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
            print(args.phase, i + 1, flush=True)
    print("Opportunities", sum(r["flags"]["opportunity"] for r in records),
          "both", sum(r["flags"]["both"] for r in records),
          "different", sum(r["policies"]["CAND"]["answer"] != r["policies"]["SOURCE"]["answer"]
                           for r in records), "actual calls", sum(r["actual"]["calls"] for r in records))
    if first:
        with (run / "first.sha256").open("x") as f:
            print(sha256((run / "first.jsonl").read_bytes()).hexdigest(), file=f)
        return
    files = sorted(run.glob("*/traces/*.json")) + [run / f"{label}.jsonl" for label in ("first", "repeat")]
    if len(files) != 56:
        raise ValueError("Output count changed")
    with (OUT / "outputs.sha256").open("x") as f:
        for file in files:
            print(sha256(file.read_bytes()).hexdigest(), "  ", file, file=f, sep="")


if __name__ == "__main__":
    main()
