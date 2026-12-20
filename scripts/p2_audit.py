"""Replay and audit the sealed head-to-head P2 comparison, without model calls."""
from collections import Counter
import json
from pathlib import Path
from unittest.mock import patch

from medharness import adjacent_evidence as policy
from medharness.cli import load_config
from medharness.llm import LLM
from scripts import p2_run as run
from scripts.p2_checkpoint import traces


def read(path):
    return json.loads(path.read_bytes())


def accepted_counts(paths):
    audit = read(run.ROOT / "checkpoint/audit.json")
    counts = Counter()
    for trace in traces(Path("/home/qiurui96/MedicalHarness/data/w14"), audit["source_sha256"]["traces"]):
        row = paths[trace["qid"]]
        checks = [e["candidate"] for e in trace["events"][:row["counters"]["before"]]
                  if e["stage"] in ("study_check", "report_check") and e["accepted"]]
        for cid in row["anchor_ids"]:
            if cid:
                matches = checks.count(row["candidates"][cid])
                assert matches > 0
                counts[matches] += 1
    assert sum(counts.values()) == audit["totals"]["anchors"]
    return dict(counts)


def replay(p, row, models, order, check_traces):
    original = {}
    for key in order:
        for event in row["policies"][key]["events"]:
            assert original.setdefault(event["sha256"], event) == event
    expected = iter(original.values())

    def respond(llm, instruction, payload, schema, limit):
        event = next(expected)
        assert event["usage"]["model"] == llm.model
        assert event["sha256"] == run.digest([vars(llm), event["stage"], instruction, payload, schema, limit])
        return event["response"], event["usage"], event["error"]

    with patch.object(run, "ask", respond), patch.object(LLM, "chat", side_effect=AssertionError("offline")):
        assert run.one(models, p, order) == row
    assert next(expected, None) is None
    assert len(original) <= 5
    for k, v in row["policies"].items():
        d = v["decision"]
        seq = v["answer"].copy()
        if d["accepted"]:
            pos = int(row["gap"]["after"][1:])
            anchor = p["answer"][pos-1]
            added = seq.pop(pos)
            assert policy.reports(p, added) == policy.reports(p, anchor)
            if d["kind"] == "source":
                assert k == "SOURCE"
                sid, = added["spans"]
                assert sid in anchor["spans"] and p["spans"][sid]["view"] == "abstract"
                assert added["text"] == p["spans"][sid]["text"]
            else:
                assert d["choice"] in p["checked"] and added == p["candidates"][d["choice"]]
        assert seq == p["answer"]
    if check_traces:
        for k in ("STOP", *order):
            t = read(run.ROOT / "run" / k / "traces" / (p["qid"] + ".json"))
            answer = p["answer"] if k == "STOP" else row["policies"][k]["answer"]
            assert t["question"] == p["question"] and t["answer"] == answer
            assert t["spans"] == {i: p["spans"][i] for a in answer for i in a["spans"]}
            assert t["docs"] == {sp["key"]: p["docs"][sp["key"]] for sp in t["spans"].values()}
    return list(original.values())


def cohort(row):
    if row["flags"]["both"]:
        return "both"
    if row["flags"]["opportunity"]:
        return "lines_only"
    return "no_extra_option"


def execute():
    paths = {p["qid"]: p for p in run.paths()}
    cfg = load_config("configs/w15_recheck.toml")
    models = {k: LLM(**cfg[k]) for k in ("llm", "verifier")}
    report = dict(accepted_events_per_anchor=accepted_counts(paths),
                  baseline_tokens=sum(p["cost"]["prompt_tokens"] + p["cost"]["completion_tokens"]
                                      for p in paths.values()))
    phases = []
    for label in ("first", "repeat"):
        batch = [json.loads(x) for x in (run.ROOT / "run" / (label + ".jsonl")).read_text().splitlines()]
        physical, changes = [], []
        for i, (q, row) in enumerate(zip(paths if label == "first" else reversed(paths), batch, strict=True)):
            order = list(run.POLICIES if i % 2 == 0 else run.POLICIES[::-1])
            physical += replay(paths[q], row, models, order, label == "first")
            if row["policies"]["CAND"]["answer"] != row["policies"]["SOURCE"]["answer"]:
                changes.append(q)
        both = [e for row in batch for a in row["policies"].values() for e in a["events"]]
        r = report[label] = dict(physical=run.cost(physical), changed=changes, strata=Counter(map(cohort, batch)),
                                  logical=run.cost(both), reused_calls=len(both)-len(physical),
                                  lengths=sum(e["usage"]["finish"] == "length" for e in physical))
        for k in run.POLICIES:
            records = [row["policies"][k] for row in batch]
            r[k] = dict(logical=run.cost([e for rec in records for e in rec["events"]]),
                        edits={row["qid"]: dict(kind=row["policies"][k]["decision"]["kind"],
                                                position=int(row["gap"]["after"][1:])+1, group=cohort(row))
                               for row in batch if row["policies"][k]["decision"]["accepted"]},
                        funnel=Counter(rec["decision"]["stage"] for rec in records))
        phases.append({r["qid"]: r for r in batch})
    first, repeat = phases
    report["stability"] = {}
    for k in run.POLICIES:
        stable = [q for q in paths if first[q]["policies"][k]["answer"] == repeat[q]["policies"][k]["answer"]]
        touched = sorted(set(report["first"][k]["edits"]) | set(report["repeat"][k]["edits"]))
        report["stability"][k] = dict(exact=len(stable), touched=touched, repeated=sorted(set(touched) & set(stable)))
    report["identical_gaps"] = sum(first[q]["gap"] == repeat[q]["gap"] for q in paths)
    return report


def dependencies(report):
    result = []
    rows = read(run.OUT / "readings.json")
    for row in rows:
        q = row["qid"]
        for key in run.POLICIES:
            edit = report["first"][key]["edits"].get(q)
            if not edit:
                continue
            pos = edit["position"]
            a = row["arms"][key]
            full = {j for j, d in enumerate(a["verdicts"], 1) if d["support"] == "full"}
            gains = {}
            for item in a["grounded"]:
                absent = [k for k in ("STOP", *run.POLICIES) if item not in row["arms"][k]["grounded"]]
                if not absent:
                    continue
                idx = int(item.split(".n")[1])-1
                groups = {r: [g for g in data["groups"][idx] if set(g) <= full]
                          for r, data in a["readers"].items()}
                assert all(groups.values())
                gains[item] = dict(absent=absent, groups=groups,
                                   requires_insertion=all(pos in g for gs in groups.values() for g in gs))
            result.append(dict(qid=q, policy=key, **edit, insertion_full=pos in full, gains=gains))
    return result


if __name__ == "__main__":
    report = execute()
    if (run.OUT / "readings.json").exists():
        report["dependency"] = dependencies(report)
        dst = run.OUT / "execution.json"
        payload = json.dumps(report, indent=2) + "\n"
        if not dst.exists():
            with dst.open("x") as f:
                f.write(payload)
        if payload != dst.read_text():
            raise ValueError("Changed P2 audit")
    print("Verified both passes and 54 traces. Accepted event histogram", report["accepted_events_per_anchor"])
