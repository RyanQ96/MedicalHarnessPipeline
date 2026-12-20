"""EF4A generation. The scoring module alone opens labels."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import evidence_first as ef, requirement_check as rc
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import Harness, State
from scripts.w13_controls import preflight

INPUT = "96917c4d36f9c4aa1545b5993276c9876436392faebc99ccd1967bb105170ae4"


def archive():
    for line in Path("docs/results/ef3b/outputs.sha256").read_text().splitlines():
        code, path = line.split()
        if "/L/" not in path:
            continue
        raw = Path(path).read_bytes()
        if sha256(raw).hexdigest() != code:
            raise ValueError("EF3B source changed")
        yield json.loads(raw)


def local(t, ids):
    key = t["spans"][ids[0]]["key"]
    if any(ef.evidence_map._source(t, sid)["key"] != key for sid in ids):
        raise ValueError("Cross-report contamination")
    return [t["spans"][i]["text"] for i in ids], t["docs"][key]["year"]


def spend(events):
    uses = [e.get("usage") or {} for e in events]
    return sum(x.get("prompt", 0) + x.get("completion", 0) for x in uses)


def errors(events):
    for e in events:
        if "LLM request" in str(e.get("error")):
            raise RuntimeError(e["error"])
    return sum(bool(e.get("error")) or (e.get("usage") or {}).get("finish") == "length" for e in events)


def describe(states, events):
    return dict(state=rc.conjunction(states), any=rc.YES in states,
                tokens=spend(events), errors=errors(events))


def prepare(writer, question, synthetic):
    requests, event = rc.plan(writer, question)
    result = dict(question=question, requests=requests, plan=event)
    errors([event])
    if synthetic:
        state = State("control", question)
        Harness.plan(SimpleNamespace(llm=writer), state)
        result.update(facets=state.plan["facets"] or [question], original=state.events[-1])
    return result


def crosses(verifier, requests, ids, texts, year, bound, conflict=True):
    if not bound:
        return []
    return [dict(request=i, **rc.match(verifier, request, ids, texts, year, conflict))
            for i, request in enumerate(requests, 1)]


def synthetic(row, plan, verifier, first):
    texts = [row["result"], *row["context"]]
    ids = [f"line{i}" for i in range(1, len(texts) + 1)]
    bound, blind = rc.bind(verifier, texts)
    scope = []
    links = []
    status = rc.OPEN
    requested = dict(enumerate(plan["facets"], 1))
    if bound:
        evidence = dict(question=row["question"], requested=requested, publication=None,
                        title=None, result=texts[0], context=texts[1:])
        raw, event = ef._ask_json(verifier, "finding_scope", ef._SCOPE, evidence, ef._SCOPE_SCHEMA, 1024)
        scope.append(event)
        if not event["error"] and raw.get("mismatch") is True:
            status = rc.NO
        elif (not event["error"] and raw.get("mismatch") is False
              and ef._valid(raw.get("relevant"), requested)):
            links = raw["relevant"]
    a = describe([rc.YES if i in links else status for i in requested],
                 ([plan["original"]] if first else []) + [blind, *scope])
    edges = crosses(verifier, plan["requests"], ids, texts, None, bound)
    calls = ([plan["plan"]] if first else []) + [blind]
    b = describe([e["B"] for e in edges], calls + [e["calls"][0] for e in edges])
    c = describe([e["C"] for e in edges], calls + [call for e in edges for call in e["calls"]])
    assert all(e["B"] == rc.YES or e["C"] != rc.YES for e in edges)
    return dict(id=row["id"], arms=dict(A=a, B=b, C=c), bound=bound, blind=blind, scope=scope,
                links=links, edges=edges, plan_charged=first)


def retired(t, plan, verifier):
    cases = []
    for i, original in enumerate(t["events"]):
        if original["stage"] != "bind_finding":
            continue
        ids = original["sources"]
        texts, year = local(t, ids)
        bound = rc.eligible(original["response"] or {}, original, len(ids))
        baseline = t["events"][i+1] if bound else None
        if baseline and (baseline["stage"] != "finding_scope" or baseline["sources"] != ids):
            raise ValueError("Scope trace misalignment")
        edges = crosses(verifier, plan["requests"], ids, texts, year, bound)
        calls = [call for edge in edges for call in edge["calls"]]
        cases.append(dict(ids=ids, original=original["requests"], scope=baseline and baseline["response"],
                          bound=bound, edges=edges, errors=errors(calls)))
    return dict(qid=t["qid"], requests=plan["requests"], candidates=cases)


def run(writer, verifier, path, rows, workers):
    studies = list(archive())
    first = {}
    for row in rows:
        first.setdefault(row["question"], row["id"])
    extended = [t["question"] for t in studies]
    assert len(rows) == 36 and len(first) == 12 and not set(extended) & first.keys()
    with ThreadPoolExecutor(workers) as executor:
        plans = list(executor.map(lambda q: prepare(writer, q, q in first), [*first, *extended]))
        index = {p["question"]: p for p in plans}
        (path / "plans.json").write_text(json.dumps(plans, indent=2))
        print("Generated", len(plans), "question-only plans", flush=True)
        def one(row):
            return synthetic(row, index[row["question"]], verifier, row["id"] == first[row["question"]])
        with (path / "pairs.jsonl").open("x") as f:
            for row in executor.map(one, rows):
                print(json.dumps(row), file=f, flush=True)
        print("Finished all fixed controls", flush=True)
        history = list(executor.map(lambda t: retired(t, index[t["question"]], verifier), studies))
        (path / "history.json").write_text(json.dumps(history, indent=2))
        print("Recorded", sum(len(r["candidates"]) for r in history), "prior inputs", flush=True)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("data/ef4a"))
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    raw = (args.root / "inputs.jsonl").read_bytes()
    if sha256(raw).hexdigest() != INPUT:
        raise ValueError("Invalid control input")
    rows = [json.loads(x) for x in raw.splitlines()]
    if any(set(r) != {"id", "question", "result", "context"} for r in rows):
        raise ValueError("Unexpected generation data")
    cfg = load_config("configs/w15_recheck.toml")
    preflight(cfg)
    path = args.root / "run"
    path.mkdir(exist_ok=False)
    run(LLM(**cfg["llm"]), LLM(**cfg["verifier"]), path, rows, args.workers)


if __name__ == "__main__":
    main()
