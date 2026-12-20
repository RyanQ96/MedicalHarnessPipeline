"""Run paired P5.V checks on an unlabeled JSON array. Offline unless --live."""
import argparse
from collections import Counter
from functools import partial
import json
from pathlib import Path
import sys
from types import SimpleNamespace

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medharness.p5_role_verifier import MODES, verify


def _summary(rows):
    called = [r for r in rows if r["called"]]
    blocked = [r for r in rows if not r["pre"]["ok"]]
    cost = {"calls": len(called), "prompt_chars": sum(r["prompt_chars"] for r in called)}
    for k in ("prompt", "completion", "seconds"):
        values = [r["usage"][k] for r in called if k in r["usage"]]
        cost[k] = round(sum(values), 5)
        cost[k + "_missing"] = len(called) - len(values)
    return dict(n=len(rows), pre=dict(eligible=len(rows) - len(blocked), blocked=len(blocked),
                                    flags=dict(Counter(f for r in blocked for f in r["pre"]["flags"]))),
                post=dict(status=dict(Counter(r["status"] for r in called)),
                          errors=dict(Counter(r["error"] for r in called if r["error"]))),
                final=dict(Counter(r["status"] for r in rows)), accepted=sum(r["accepted"] for r in rows), cost=cost)


def run(items, llm=None, mode="all"):
    """IDs are for pairing only. Do not pass IDs, other arms or reference labels to the model."""
    if not isinstance(items, list) or not all(isinstance(x, dict) and isinstance(x.get("id"), str)
                                              and x["id"].strip() for x in items):
        raise ValueError("Expected a JSON list of objects with nonempty string ids")
    if len({x["id"] for x in items}) != len(items):
        raise ValueError("Duplicate id")
    modes = MODES if mode == "all" else (mode,)
    if not set(modes) <= set(MODES):
        raise ValueError("Invalid mode")
    rows = [verify(item, llm, m) for item in items for m in modes]
    return dict(rows=rows, summary={m: _summary([r for r in rows if r["mode"] == m]) for m in modes})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, help="New JSON file; default stdout")
    p.add_argument("--mode", choices=(*MODES, "all"), default="all")
    p.add_argument("--live", action="store_true", help="Allow one request per eligible item and arm")
    p.add_argument("--base-url", help="Root without /v1, e.g. http://localhost:PORT")
    p.add_argument("--model")
    p.add_argument("--reasoning-effort", choices=("low", "medium", "high"))
    args = p.parse_args(argv)
    if args.live and not (args.base_url and args.model):
        p.error("--live requires --base-url and --model")
    if not args.live and (args.base_url or args.model or args.reasoning_effort):
        p.error("Endpoint options require --live")
    if args.output and (args.output.exists() or not args.output.parent.is_dir()):
        p.error("Use a new output file in an existing directory")
    items = json.loads(args.input.read_text(encoding="utf-8"))
    client = None
    if args.live:
        from medharness.llm import LLM
        client = LLM(base_url=args.base_url, model=args.model, reasoning_effort=args.reasoning_effort)
        client = SimpleNamespace(chat=partial(client.chat, retries=1))
    result = run(items, client, args.mode)
    if args.output:
        with args.output.open("x", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
            f.write("\n")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
