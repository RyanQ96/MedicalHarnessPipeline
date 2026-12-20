"""Archive-preserving two-source comparison. No scorer input during generation."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from medharness import bounded_contrast as policy
from medharness.cli import load_config
from medharness.llm import LLM
from scripts.p1_run import save
from scripts.p2_run import Calls, cost
from scripts.p3_checkpoint import evidence, render_bytes

ROOT, OUT = Path("data/p3"), Path("docs/results/p3")
POLICIES = ("N", "E")


def one(models, p, order):
    calls = Calls(models)
    results = {}
    old = render_bytes(p, p["answer"])
    for arm in order:
        calls.events = []
        ids = evidence(p, arm == "E")
        result = policy.run(p, ids, calls)
        visible = policy.export_check(p, result["answer"])
        after = render_bytes(p, result["answer"])
        if visible != result["decision"]["accepted"] or (old != after) != visible:
            raise ValueError("Not a visible contrast change")
        if len(calls.events) > 2:
            raise ValueError("Call limit exceeded")
        results[arm] = dict(result, sides=ids, events=calls.events, cost=cost(calls.events),
                            export_sha=sha256(after).hexdigest())
    a, b = (results[k] for k in POLICIES)
    extra = a["sides"] != b["sides"]
    if not extra and a != b:
        raise ValueError("Identical requests diverged")
    return dict(qid=p["qid"], order=order, available=bool(p["pair"]), extra=extra, policies=results,
                stop_sha=sha256(old).hexdigest(), actual=cost(calls.physical.values()))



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
    print("Usable pairs", sum(r["available"] for r in records), "expanded", sum(r["extra"] for r in records),
          "edited", sum(any(a["decision"]["accepted"] for a in r["policies"].values()) for r in records),
          "physical calls", sum(r["actual"]["calls"] for r in records))
    if first:
        if not any(a["decision"]["accepted"] for r in records for a in r["policies"].values()):
            raise RuntimeError("No changes to the answer text. Stop here.")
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
