"""Reproduce both passes from their model returns and account for shared work."""
from collections import Counter
from copy import deepcopy
import json
from types import SimpleNamespace
from unittest.mock import patch

from medharness.cli import load_config
from medharness.llm import LLM
from scripts.p1_run import ROOT, OUT, Pair, SHARED, load_paths
from scripts.p1_blind import frozen


def ledger(costs):
    costs = list(costs)
    return dict(calls=sum(r["llm_calls"] for r in costs),
                tokens=sum(r["prompt_tokens"] + r["completion_tokens"] for r in costs),
                model_seconds=round(sum(r["llm_seconds"] for r in costs), 3))


def without_time(d):
    return {k: v for k, v in d.items() if k != "seconds"}


def verify(h, path, record, traces):
    pending = []
    for n, key in enumerate(record["order"]):
        row = record["policies"][key]
        for e in row["events"]:
            if "response" in e and (not n or e["stage"] not in SHARED):
                pending.append(e)

    def replay(s, llm, stage, system, data, schema, limit):
        event = pending.pop(0)
        assert event["stage"] == stage
        assert llm.model == event["usage"]["model"]
        if stage == "recheck_source":
            assert set(data) == {"claim", "evidence"}
        if "selected_gap" in data:
            assert data["selected_gap"]["id"] == event["gap_id"]
            if stage != "recheck_scope":
                assert data["bound_request_text"] in s.question
        s.events.append(deepcopy(event))
        return {} if event["error"] else event["response"]

    with patch.object(LLM, "chat", side_effect=AssertionError("network forbidden")):
        rebuilt = Pair(replay).run(h, path, record["order"])
    assert not pending
    for key in ("qid", "eligible", "shared", "actual"):
        assert record[key] == rebuilt[key]
    for k in ("P0", "P1"):
        before, after = record["policies"][k], rebuilt["policies"][k]
        assert before["answer"] == after["answer"] and before["decision"] == after["decision"]
        assert before["requests"] == after["requests"]
        assert json.loads(json.dumps(after.get("gap"))) == before.get("gap")
        assert without_time(before["cost"]) == without_time(after["cost"])
        assert list(map(without_time, before["events"])) == list(map(without_time, after["events"]))
    if traces is not None:
        for k, t in traces.items():
            rows = path["answer"] if k == "STOP" else record["policies"][k]["answer"]
            assert t["answer"] == rows
            assert t["spans"] == {sid: path["spans"][sid] for r in rows for sid in r["spans"]}
            assert t["docs"] == {s["key"]: path["docs"][s["key"]] for s in t["spans"].values()}
    for name in ("llm_calls", "prompt_tokens", "completion_tokens"):
        assert sum(r["cost"][name] for r in record["policies"].values()) == (
            record["shared"][name] + record["actual"][name])


def analyze():
    _, traces, _ = frozen()
    paths = load_paths()
    base = {p["qid"]: p for p in paths}
    cfg = load_config("configs/w15_recheck.toml")
    h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]))
    logs = {}
    report = dict(control=ledger(p["cost"] for p in paths),
                  setup=json.loads((ROOT / "run/preflight.json").read_text()),
                  extra_synthetic_setup_calls_without_token_log=2)
    for label in ("first", "repeat"):
        rows = [json.loads(s) for s in (ROOT / ("run/" + label + ".jsonl")).read_text().splitlines()]
        ordered = paths if label == "first" else paths[::-1]
        for i, (path, row) in enumerate(zip(ordered, rows, strict=True)):
            assert row["qid"] == path["qid"]
            assert row["order"] == (["P0", "P1"] if i % 2 == 0 else ["P1", "P0"])
            verify(h, path, row, traces[row["qid"]] if label == "first" else None)
        logs[label] = {r["qid"]: r for r in rows}
        out = report[label] = dict(opportunities=[r["qid"] for r in rows if r["eligible"]],
                                   changed=[r["qid"] for r in rows if r["policies"]["P0"]["answer"]
                                            != r["policies"]["P1"]["answer"]],
                                   shared=ledger(r["shared"] for r in rows),
                                   actual=ledger(r["actual"] for r in rows))
        for k in ("P0", "P1"):
            decisions = [r["policies"][k] for r in rows]
            stages = Counter(r["decision"]["stage"] for r in decisions)
            out[k] = dict(logical=ledger(r["cost"] for r in decisions), stages=stages,
                          edited=[r["qid"] for r in decisions if r["decision"]["accepted"]],
                          truncated=sum((e.get("usage") or {}).get("finish") == "length"
                                        for r in decisions for e in r["events"]))
            out[k]["pct"] = round(100 * out[k]["logical"]["tokens"] / report["control"]["tokens"], 3)
    stable = report["stability"] = {}
    for k in ("P0", "P1"):
        d = {q: [logs[p][q]["policies"][k] for p in ("first", "repeat")] for q in base}
        touched = [q for q, pair in d.items() if any(x["decision"]["accepted"] for x in pair)]
        same = [q for q, (a, b) in d.items() if a["answer"] == b["answer"]]
        stable[k] = dict(same=len(same), touched=touched, same_touched=[q for q in touched if q in same],
                         same_choice=sum(a["decision"]["cid"] == b["decision"]["cid"] for a, b in d.values()))
    return report


if __name__ == "__main__":
    report = analyze()
    target = OUT / "execution.json"
    contents = json.dumps(report, indent=2) + "\n"
    if not target.exists():
        with target.open("x") as f:
            f.write(contents)
    if contents != target.read_text():
        raise ValueError("Replay changed")
    print("Reproduced 24 paired runs and all 36 answer traces.")
