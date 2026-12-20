"""Five serial model stages and final replay of the frozen P6 state machine."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import os
import time
from unittest.mock import patch
from tokenizers import Tokenizer

from scripts import p6_writer as w, p6_service as service, p6_transport as transport
from scripts.p5_blind import load, seal, line, signature, require
from scripts.p5m_settings import probe, REVISIONS
from scripts.p5m_serve import CACHE
from scripts.p6_preflight import panel, PAPER

BASE = Path("data/p6")
LOG = BASE / "calls"


def frozen():
    for name in ("freeze", "transport"):
        for row in (PAPER / (name + ".sha256")).read_text().splitlines():
            expected, path = row.split()
            require(sha256(Path(path).read_bytes()).hexdigest() == expected, path)


def body(req):
    writing = req["setting"] == "qwen_off"
    data = dict(model=service.QWEN if writing else service.GPT, seed=0, temperature=0,
                max_tokens=req["cap"], messages=[dict(role="system", content=req["system"]),
                    dict(role="user", content=line(req["payload"]))],
                response_format=dict(type="json_schema", json_schema=dict(name="output", schema=req["schema"])))
    if writing:
        data["chat_template_kwargs"] = dict(enable_thinking=False)
    else:
        data["reasoning_effort"] = "low"
    return data


class Deferred(Exception):
    pass


def stage_request(req, repairing):
    if req["setting"] == "gpt_low":
        return 4 if repairing else 2
    if req["system"] == w.RECHECK:
        return 5
    if req["system"] in (w.CHECK, w.PATCH):
        return 3
    require(req["system"] in (w.WRITE, w.planning.PLAN), "Unplanned operation")
    return 1


def path_for(i, stage, number):
    return LOG / str(i) / f"{stage}-{number}"


def walk(i, pair, current, run=None):
    # Preparation for Qwen has no dependency on R or A admission. Deliberately
    # unavailable admission during stage 1 cannot reach the real C review.
    repairing, counts, replay = False, [0] * 6, []

    def infer(req):
        nonlocal repairing
        if req["system"] == w.CHECK:
            repairing = True
        stage = stage_request(req, repairing)
        if stage > current:
            if current == 1 and stage == 2:
                return dict(value=None, finish="deferred", prompt=None, completion=None)
            raise Deferred
        counts[stage] += 1
        path = path_for(i, stage, counts[stage])
        request = body(req)
        if stage == current and run is not None:
            run(path, req, request)
        require(load(path.with_suffix(".request")) == request, "Causal request or schedule drift")
        record = load(path.with_suffix(".json"))
        meta = record["meta"]
        require(meta["request"] == signature(request), "Request digest mismatch")
        replay.append((signature(req), path.name))
        return dict(finish=meta.get("finish") if meta["ok"] else meta["error"], value=record["result"],
                    prompt=meta.get("prompt"), completion=meta.get("completion"))

    try:
        result = w.execute(*pair, infer)
    except Deferred:
        return None
    if current == 6:
        require([e["digest"] for e in result["events"]] == [k for k, _ in replay], "Event mismatch")
        names = {p.stem for p in (LOG / str(i)).glob("*.json")}
        require({p for _, p in replay} == names and len(names) == len(replay), "Unused or missing responses")
        return dict(input=pair[0], result=result, replay_order=[p for _, p in replay])
    return True


def pending(i, pair, stage):
    if stage < 3:
        return True
    return walk(i, pair, stage - 1) is None


def run_stage(stage, model, rows, destinations):
    todo = [(i, pair) for i, pair in enumerate(rows, 1) if pending(i, pair, stage)]
    if not todo:
        return 0
    tokenizer = Tokenizer.from_file(str(CACHE / ("models--" + model.replace("/", "--"))
                                         / "snapshots" / REVISIONS[model] / "tokenizer.json"))
    mode = "qwen_off" if model == service.QWEN else "gpt_low"
    t0 = time.monotonic()
    with service.serving(model, stage) as owner, patch.object(transport, "PORTS", service.PORTS):
        if stage <= 2:
            test = probe(mode)
            test["max_tokens"] = 128 if stage == 1 else 256
            result = transport.issue(owner, mode, test, BASE / "probe" / f"{stage}.json", synthetic=True)
            print("probe", mode, result["meta"], flush=True)
            require(result["meta"]["ok"], "Synthetic preflight unavailable")

        def dispatch(path, req, request):
            require(request["model"] == model and mode == req["setting"], "Unexpected model")
            seal(path.with_suffix(".request"), request)
            # The two plain text messages have no tools or media. Reserve 2,048
            # additional tokens for formatting in either template.
            count = sum(len(tokenizer.encode(x["content"], add_special_tokens=False).ids)
                        for x in request["messages"])
            if count + 2048 + req["cap"] > 32768:
                seal(path.with_suffix(".json"), dict(meta=dict(ok=False, error="context_limit",
                     request=signature(request), elapsed=0, prompt=None, completion=None), result=None))
                return
            transport.issue(owner, mode, request, path.with_suffix(".json"), admission=mode == "gpt_low")

        with ThreadPoolExecutor(max_workers=3) as workers:
            list(workers.map(lambda job: walk(*job, stage, dispatch), todo))
    paths = sorted(LOG.glob(f"*/{stage}-*.json"))
    elapsed = time.monotonic() - t0
    destinations.append(dict(stage=stage, elapsed=elapsed, items=len(todo), recorded=len(paths)))
    print("Closed stage", stage, "items", len(todo), "records", len(paths),
          "wall", round(elapsed, 1), flush=True)
    return len(paths)


def finalize(rows, check):
    for i, pair in enumerate(rows, 1):
        val = walk(i, pair, 6)
        require(val is not None, "No complete state")
        seal(BASE / "outputs" / f"{i}.json", val, check)
    files = sorted(p for d in ["calls", "outputs", "probe"] for p in (BASE / d).rglob("*") if p.is_file())
    seal(BASE / "results.lock", {str(p): sha256(p.read_bytes()).hexdigest() for p in files}, check)


def main(check):
    os.umask(0o077)
    frozen()
    rows = panel()
    if not check:
        start = time.time()
        seal(BASE / "dispatch.lock", dict(start=start))
        destinations = []
        with patch.object(service, "BASE", service.BASE.parent / "dispatch_service"):
            for stage, model in enumerate(service.STAGES, 1):
                run_stage(stage, model, rows, destinations)
        seal(BASE / "timing.json", dict(start=start, wall_seconds=time.time() - start, stages=destinations))
    finalize(rows, check)
    print("Six complete output records verified", flush=True)


if __name__ == "__main__":
    from argparse import ArgumentParser
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    main(parser.parse_args().check)
