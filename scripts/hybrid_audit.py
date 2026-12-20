"""Audit the frozen policy without generation. Reconstruct both passes' exact requests."""
from collections import Counter
import json
from pathlib import Path
from statistics import mean, median
from types import SimpleNamespace
from unittest.mock import patch

from medharness import hybrid_preserve as policy, scope_synthesis as ss
from medharness.cli import load_config
from scripts.hybrid_checkpoint import digest, encoded
from scripts.hybrid_run import load


def key(r):
    return r["arm"], r["qid"]


def fmt(text):
    return " ".join(text.casefold().replace("’", "'").replace("‘", "'").split())


def rejection(question, decision, calls):
    if decision["stage"] != "unlinked_question":
        return None
    pick = calls[0]["response"]
    phrase = pick.get("request", "").strip()
    if not pick.get("missing", "").strip() or len(phrase) < 3:
        return "empty reason or short phrase"
    if fmt(phrase) in fmt(question):
        return "typography or case"
    if phrase in policy._PICK:
        return "prompt echo"
    if "%" in phrase or " mm Hg" in phrase:
        return "answer-like text"
    return "nonliteral wording"


def replay(path, row):
    calls = [e for e in row["events"] if e["stage"] != "recheck_link"]
    signatures = {}
    cfg = load_config("configs/w15_recheck.toml")
    h = SimpleNamespace(llm=object(), cfg=cfg)

    def fake(s, llm, stage, instruction, payload, schema, limit):
        e = calls[len(signatures)]
        if e["stage"] != stage or stage in signatures:
            raise ValueError("Unexpected call")
        model = cfg["llm" if llm is h.llm else "verifier"]
        signatures[stage] = digest([model, instruction, payload, schema, limit])
        s.log(stage, 0, usage=e["usage"], error=e["error"], response=e["response"])
        return {} if e["error"] else e["response"]

    with patch.object(ss, "_call", fake):
        answer, decision, events = policy.run(h, path)
    def strip(es):
        return encoded([{k: v for k, v in e.items() if k != "seconds"} for e in es])
    if (answer != row["answer"] or decision != row["decision"]
            or strip(events) != strip(row["events"]) or len(signatures) != len(calls)):
        raise ValueError("Failed replay")
    return signatures


def std_cost(x):
    return x["cost"]["prompt_tokens"] + x["cost"]["completion_tokens"]


def make(root):
    paths = load(root / "checkpoint/paths.jsonl")
    runs = [[json.loads(line) for line in (root / "run" / f"{name}.jsonl").read_text().splitlines()]
            for name in ("first", "repeat")]
    if list(map(key, paths)) != list(map(key, runs[0])) or list(map(key, paths[::-1])) != list(map(key, runs[1])):
        raise ValueError("Unexpected path ordering")
    scores = json.loads(Path("docs/results/hybrid/summary.json").read_text())
    details = []
    for x, first, repeat in zip(paths, runs[0], runs[1][::-1], strict=True):
        s, r = replay(x, first), replay(x, repeat)
        a, b = first["decision"], repeat["decision"]
        links = [e for e in first["events"] if e["stage"] == "recheck_link"]
        if a["accepted"] and (not links or first["answer"] != x["answer"] + [x["candidates"][a["cid"]]]):
            raise ValueError("Unverified append")
        details.append(dict(arm=x["arm"], qid=x["qid"], cohort=x["cohort"], stage=a["stage"],
                            repeat_stage=b["stage"], source=a.get("source"), cid=a["cid"], repeat_cid=b["cid"],
                            first_calls=s, repeat_calls=r, seconds=first["seconds"],
                            first_tokens=std_cost(first), baseline_tokens=std_cost(x),
                            link_problem=rejection(x["question"], a, first["events"]),
                            truncated=sum((v.get("usage") or {}).get("finish") == "length"
                                          for v in first["events"]),
                            repeat_truncated=sum((v.get("usage") or {}).get("finish") == "length"
                                                for v in repeat["events"]),
                            changed=a["accepted"] or b["accepted"],
                            offered=Counter(a["offered"].values()),
                            same_answer=first["answer"] == repeat["answer"]))
    metrics = {}
    for name in ("A", "C", "all"):
        panel = [r for r in details if name in ("all", r["arm"])]
        live = [r for r in panel if r["changed"]]
        by_source = {}
        for source in ("eligible", "not_admitted"):
            selected = [r for r in panel if r["source"] == source]
            by_source[source] = dict(offered=sum(r["offered"][source] for r in panel), nominated=len(selected),
                                     outcomes=Counter(r["stage"] for r in selected))
        added = sum(r["first_tokens"] for r in panel)
        prior = sum(r["baseline_tokens"] for r in panel)
        times = [r["seconds"] for r in panel]
        metrics[name] = dict(paths=len(panel), changed_either=len(live),
            same_answer=sum(r["same_answer"] for r in panel), same_changed=sum(r["same_answer"] for r in live),
            same_nomination=sum(r["cid"] == r["repeat_cid"] for r in panel),
            outcomes=Counter(r["stage"] for r in panel), sources=by_source,
            unlinked=Counter(r["link_problem"] for r in panel if r["link_problem"]),
            truncated=sum(r["truncated"] for r in panel), repeat_truncated=sum(r["repeat_truncated"] for r in panel),
            calls=sum(len(r["first_calls"]) for r in panel), additional_tokens=added,
            original_tokens=prior, overhead=added/prior, seconds_mean=mean(times), seconds_median=median(times))
    a = metrics["A"]
    result = scores["all"]
    controls = result["arms"]
    gates = dict(net_two=result["pairs"]["A1-A0"]["grounded"]["delta"] >= 2,
                 stable_cohorts=all(scores[k]["pairs"]["A1-A0"]["grounded"]["delta"] >= 0 for k in ("EF1", "EF2")),
                 stable_answers=a["same_answer"]/a["paths"] >= .9,
                 affordable=a["overhead"] <= .08)
    for field in ("unsupported", "misbound_any", "overreach", "empty"):
        gates[field] = controls["A1"][field] <= controls["A0"][field]
    return dict(eligible_for_fresh_test=all(gates.values()), gates=gates, metrics=metrics, details=details)


if __name__ == "__main__":
    summary = make(Path("data/hybrid"))
    path = Path("docs/results/hybrid/execution.json")
    data = json.dumps(summary, indent=2) + "\n"
    if path.exists() and path.read_text() != data:
        raise ValueError("Stale execution summary")
    if not path.exists():
        path.write_text(data)
    print(json.dumps(summary["metrics"]))
