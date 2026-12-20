"""Serial experimental adapter. Execute the frozen P0 code for both policies."""
from argparse import ArgumentParser
from copy import deepcopy
from hashlib import sha256
import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from medharness import request_binding as binding, scope_synthesis as synth
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.hybrid_run import one
from scripts.w13_controls import preflight

ROOT = Path("data/p1")
OUT = Path("docs/results/p1")
SHARED = ("preserve_pick", "recheck_source")


def digest(x):
    return sha256(json.dumps(x, ensure_ascii=False).encode()).hexdigest()


def usage(events):
    return State("", "", events=events).cost()


class Pair:
    """Cache only a path's nomination and blind evidence verdict, within a pass.

    Intercept the three named checks at their input boundary. Leave P0 and the
    common output interpretation intact except for P1's literal request binding.
    Never run multiple adapters concurrently in one process.
    """
    def __init__(self, caller):
        self.caller = caller
        self.cache = {}

    def call(self, s, llm, stage, system, data, schema, limit):
        request = None
        local = self.policy == "P1" and stage not in SHARED
        if local:
            if self.gap is None:
                if stage != "recheck_scope":
                    raise ValueError("Cannot proceed without a gap")
                s.log("binding_refused", time.time(), reason="nonunique_quote")
                return {}
            system, data = binding.local_check(stage, data, self.gap, self.request)
            request = data["bound_request"]
        code = digest([vars(llm), stage, system, data, schema, limit])
        if stage in self.hashes:
            raise ValueError("Repeated call")
        self.hashes[stage] = code
        if stage in self.cache:
            expected, event, result = self.cache[stage]
            if code != expected:
                raise ValueError("Nonidentical shared request")
            s.events.append(deepcopy(event))
            out = deepcopy(result)
        else:
            out = self.caller(s, llm, stage, system, data, schema, limit)
            if stage in SHARED:
                self.cache[stage] = (code, deepcopy(s.events[-1]), deepcopy(out))
        if self.policy == "P1" and stage == "preserve_pick":
            self.gap = binding.bind(s.question, out)
        if local:
            s.events[-1].update(gap_id=self.gap.id, bound_request=request)
            if stage == "recheck_scope":
                idx = out.get("request")
                if type(idx) is not int or idx not in self.gap.requests:
                    s.log("binding_refused", time.time(), reason="no_local_match" if not idx else "request_outside_quote")
                    return {}
                self.request = idx
        return out

    def run(self, h, path, order):
        results = {}
        for arm in order:
            self.policy, self.hashes, self.request, self.gap = arm, {}, None, None
            with patch.object(synth, "_call", self.call):
                result = one(h, path)
            result["requests"] = self.hashes
            if arm == "P1":
                result["gap"] = vars(self.gap) if self.gap else None
            results[arm] = result
        a, b = results["P0"], results["P1"]
        for stage in SHARED:
            if a["requests"].get(stage) != b["requests"].get(stage):
                raise ValueError("The shared prefix diverged")
        if a["decision"]["cid"] != b["decision"]["cid"]:
            raise ValueError("Different proposal")
        for key in ("offered", "exclusions"):
            if a["decision"][key] != b["decision"][key]:
                raise ValueError("Different menus")
        # A failed source, invalid proposal or date prevents any action by design.
        src = [e for e in a["events"] if e["stage"] in SHARED]
        eligible = ("recheck_source" in self.cache and bool(a["decision"]["checks"]["support"])
                    and a["decision"]["checks"]["date_ok"]
                    and all(not e.get("error") and (e.get("usage") or {}).get("finish") != "length" for e in src))
        if not eligible and any(r["decision"]["accepted"] for r in (a, b)):
            raise ValueError("Ineligible addition")
        physical = src + [e for r in (a, b) for e in r["events"] if e["stage"] not in SHARED]
        return dict(qid=path["qid"], order=order, eligible=eligible, shared=usage(src),
                    actual=usage(physical), policies=results)


def save(root, arm, path, answer):
    spans = {sid: path["spans"][sid] for row in answer for sid in row["spans"]}
    docs = {sp["key"]: path["docs"][sp["key"]] for sp in spans.values()}
    trace = dict(qid=path["qid"], question=path["question"], answer=answer, spans=spans, docs=docs)
    with (root / arm / "traces" / (path["qid"] + ".json")).open("x") as f:
        json.dump(trace, f, ensure_ascii=False)


def load_paths():
    for line in (OUT / "freeze.sha256").read_text().splitlines():
        expected, name = line.split(maxsplit=1)
        if sha256(Path(name).read_bytes()).hexdigest() != expected:
            raise ValueError("Freeze mismatch " + name)
    paths = [json.loads(line) for line in (ROOT / "checkpoint/paths.jsonl").read_text().splitlines()]
    if len(paths) != 12 or len({p["qid"] for p in paths}) != 12:
        raise ValueError("Panel mismatch")
    return paths


def main():
    parser = ArgumentParser()
    parser.add_argument("phase", choices=["first", "repeat"])
    args = parser.parse_args()
    paths = load_paths()
    cfg = load_config("configs/w15_recheck.toml")
    h = SimpleNamespace(llm=LLM(**cfg["llm"]), cfg=cfg)
    run = ROOT / "run"
    if args.phase == "first":
        calls = []
        original = LLM.chat

        def record(*a, **kwargs):
            out, cost = original(*a, **kwargs)
            calls.append(dict(usage=cost, seconds=cost["seconds"]))
            return out, cost

        with patch.object(LLM, "chat", record):
            preflight(cfg)
        run.mkdir(exist_ok=False)
        (run / "preflight.json").write_text(json.dumps(usage(calls)) + "\n")
        for arm in ("STOP", "P0", "P1"):
            (run / arm / "traces").mkdir(parents=True)
    else:
        if (run / "first.sha256").read_text().strip() != sha256((run / "first.jsonl").read_bytes()).hexdigest():
            raise ValueError("First pass changed")
    label = args.phase
    panel = paths if label == "first" else paths[::-1]
    with (run / (label + ".jsonl")).open("x") as f:
        for i, path in enumerate(panel):
            order = ("P0", "P1") if i % 2 == 0 else ("P1", "P0")
            record = Pair(synth._call).run(h, path, order)
            if label == "first":
                save(run, "STOP", path, path["answer"])
                for arm, result in record["policies"].items():
                    save(run, arm, path, result["answer"])
            print(json.dumps(record, ensure_ascii=False), file=f, flush=True)
            print(label, i + 1, flush=True)
    if label == "first":
        batch = [json.loads(line) for line in (run / "first.jsonl").read_text().splitlines()]
        print("Shared opportunities", sum(r["eligible"] for r in batch), "different actions",
              sum(r["policies"]["P0"]["answer"] != r["policies"]["P1"]["answer"] for r in batch))
        if not any(r["eligible"] for r in batch):
            raise RuntimeError("No common supported nomination. Pause before spending more.")
        with (run / "first.sha256").open("x") as f:
            print(sha256((run / "first.jsonl").read_bytes()).hexdigest(), file=f)
        return
    files = sorted(run.glob("*/traces/*.json")) + [run / f"{label}.jsonl" for label in ("first", "repeat")]
    if len(files) != 38:
        raise ValueError("Output count changed")
    with (OUT / "outputs.sha256").open("x") as f:
        for file in files:
            print(sha256(file.read_bytes()).hexdigest(), "  ", file, file=f, sep="")


if __name__ == "__main__":
    main()
