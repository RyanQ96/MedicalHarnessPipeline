"""Independently replay the receipts and isolate reader reliance on the final comparison."""
from collections import Counter
from hashlib import sha256
import json
from unittest.mock import patch

from scripts import p2_run, p3_run as run
from scripts.p3_checkpoint import render_bytes


def reproduce(path, row, models, order, verify_traces):
    events = {}
    for arm in order:
        for event in row["policies"][arm]["events"]:
            assert events.setdefault(event["sha256"], event) == event
    pending = iter(events.values())

    def replay(model, system, data, schema, limit):
        e = next(pending)
        assert model.model == e["usage"]["model"]
        assert e["sha256"] == p2_run.digest([vars(model), e["stage"], system, data, schema, limit])
        assert set(data) == ({"question", "left", "right"} if e["stage"] == "write"
                             else {"left", "right", "interpretation", "sentence"})
        return e["response"], e["usage"], e["error"]

    with patch.object(p2_run, "ask", replay), patch.object(run.LLM, "chat", side_effect=AssertionError("offline")):
        assert row == run.one(models, path, order)
    assert next(pending, None) is None
    if verify_traces:
        for arm in ("STOP", *order):
            q = path["qid"]
            expected = path["answer"] if arm == "STOP" else row["policies"][arm]["answer"]
            trace = json.loads((run.ROOT / "run" / arm / "traces" / (q + ".json")).read_bytes())
            assert trace["question"] == path["question"] and trace["answer"] == expected
            assert trace["spans"] == {i: path["spans"][i] for r in expected for i in r["spans"]}
            assert trace["docs"] == {s["key"]: path["docs"][s["key"]] for s in trace["spans"].values()}
            assert sha256(render_bytes(path, expected)).hexdigest() == (
                row["stop_sha"] if arm == "STOP" else row["policies"][arm]["export_sha"])
    return list(events.values())


def execute():
    paths = {r["qid"]: r for r in run.paths()}
    cfg = run.load_config("configs/w15_recheck.toml")
    models = {role: run.LLM(**cfg[role]) for role in ("llm", "verifier")}
    report = dict(baseline_tokens=sum(t["cost"]["prompt_tokens"] + t["cost"]["completion_tokens"]
                                      for t in paths.values()), stability={})
    logs = []
    for phase in ("first", "repeat"):
        rows = [json.loads(s) for s in (run.ROOT / "run" / (phase + ".jsonl")).read_text().splitlines()]
        physical = []
        different, same_export_different_evidence = [], []
        for i, (q, r) in enumerate(zip(paths if phase == "first" else reversed(paths), rows, strict=True)):
            order = list(run.POLICIES if i % 2 == 0 else run.POLICIES[::-1])
            physical += reproduce(paths[q], r, models, order, phase == "first")
            n, e = r["policies"]["N"], r["policies"]["E"]
            if n["export_sha"] != e["export_sha"]:
                different.append(q)
            elif n["answer"] != e["answer"]:
                same_export_different_evidence.append(q)
        d = report[phase] = dict(physical=run.cost(physical), different=different,
            same_export_different_evidence=same_export_different_evidence,
            truncated=sum(e["usage"]["finish"] == "length" for e in physical))
        for arm in run.POLICIES:
            variants = [r["policies"][arm] for r in rows]
            d[arm] = dict(logical=run.cost([e for v in variants for e in v["events"]]),
                          stages=Counter(v["decision"]["stage"] for v in variants),
                          edits=[r["qid"] for r in rows if r["policies"][arm]["decision"]["accepted"]])
        logs.append({r["qid"]: r for r in rows})
    assert all(report[p]["physical"]["calls"] <= 36 for p in ("first", "repeat"))
    for k in run.POLICIES:
        def pair(q):
            return [batch[q]["policies"][k] for batch in logs]
        same = [q for q in paths if pair(q)[0]["export_sha"] == pair(q)[1]["export_sha"]]
        touched = sorted(set(report["first"][k]["edits"]) | set(report["repeat"][k]["edits"]))
        report["stability"][k] = dict(exact=len(same), touched=touched, same_edits=sorted(set(same)&set(touched)))
    return report, paths


def required(a, fact, n):
    i = int(fact.split(".n")[1]) - 1
    full = {i for i, v in enumerate(a["verdicts"], 1) if v["support"] == "full"}
    groups = {k: [g for g in votes["groups"][i] if set(g) <= full] for k, votes in a["readers"].items()}
    assert all(groups.values())
    return dict(required=all(n in g for vs in groups.values() for g in vs),
                any_reader_requires=any(all(n in g for g in vs) for vs in groups.values()), groups=groups)


def dependencies(paths):
    data = {}
    for r in json.loads((run.OUT / "readings.json").read_bytes()):
        q = r["qid"]
        if not paths[q]["pair"]:
            continue
        n = len(paths[q]["answer"])
        maps = r["arms"]
        comparisons = data[q] = {}
        for k, ref in (("E", "STOP"), ("N", "STOP"), ("E", "N")):
            after, before = maps[k], maps[ref]
            def changes(x, y):
                return {fact: required(x, fact, n) for fact in sorted(set(x["grounded"]) - set(y["grounded"]))}
            comparisons[k + "-" + ref] = dict(gains=changes(after, before), losses=changes(before, after))
        a = maps["STOP"]
        comparisons["fixed_group_dependency"] = [fact for fact in a["grounded"]
                                                  if required(a, fact, n)["any_reader_requires"]]
    return data


if __name__ == "__main__":
    report, paths = execute()
    if (run.OUT / "readings.json").exists():
        report["dependency"] = dependencies(paths)
        dst = run.OUT / "execution.json"
        payload = json.dumps(report, indent=2) + "\n"
        if not dst.exists():
            with dst.open("x") as f:
                f.write(payload)
        if payload != dst.read_text():
            raise ValueError("Audit changed")
    print("Verified both passes and 54 exported answer records.")
