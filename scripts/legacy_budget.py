"""Recompute the eight-question CMP25 and A0 client budgets from pinned public files.

Standard library only. No traversal, inference, unsealed traces or free-form paths.
Run with python3 -IB scripts/legacy_budget.py in the isolated checkout.
"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FINALS = {
    "cmp25-r2-00/R2A-final.json": "c780d33b6ee726161bd65dee0da796d2e6b23c5037fa93093211e59cb00b63cc",
    "cmp25-r2b-00/R2B-final.json": "abb8c77a042ecff21b6e3fb891ea4186d36b7cefc325e248a114d499944c6d16",
}
A0 = ROOT / "v2-a100-27-00/A0-01"


def check(condition):
    if not condition:
        raise ValueError("inconsistent public evidence")


def pinned(path, pin):
    check(path.resolve() == path and path.is_file())
    data = path.read_bytes()
    check(sha256(data).hexdigest() == pin)
    return data


def tokens(rows):
    return dict(attempts=len(rows), prompt=sum(r["prompt"] for r in rows),
                completion=sum(r["completion"] for r in rows))


def infer_pairs(calls, counts):
    """Diagnostic hypothesis only. Do not treat billing positions as stage labels.

    Test an initial report wave, one Qwen merge, maps, then up to three
    additional scope reads directly followed by maps. Read/map have identical
    numbered lines but a different fixed prefix per question. Require a unique
    ordered match with a constant prompt-length difference across both waves.
    """
    check(counts["report_read"] == counts["study_map"])
    n = counts["study_map"]
    q = [(int(k[1:]), r["prompt"]) for k, r in sorted(calls.items())
         if k.startswith("U") and r["model"].startswith("Qwen/")]

    def windows(size, gap, start):
        for i in range(start, len(q) - 2 * size - gap + 1):
            j = i + size + gap
            reads, maps = q[i:i + size], q[j:j + size]
            deltas = {r[1] - m[1] for r, m in zip(reads, maps, strict=True)}
            if len(deltas) == 1 and maps[-1][0] - maps[0][0] == size - 1:
                yield j + size, deltas.pop(), [r[0] for r in reads], [m[0] for m in maps]

    matches = []
    for size in range(max(1, n - 3), min(n, 8) + 1):
        for end, delta, reads, maps in windows(size, 1, 0):
            if size == n:
                matches.append((delta, reads, maps))
            else:
                for _, d, extra, late in windows(n - size, 0, end):
                    if d == delta:
                        matches.append((delta, reads + extra, maps + late))
    if len(matches) != 1:
        return {"matches": len(matches)}
    delta, reads, maps = matches[0]

    def stats(numbers):
        return dict(ordinals=numbers, **tokens([calls[f"U{i:05d}"] for i in numbers]))

    return dict(matches=1, delta=delta, read=stats(reads), map=stats(maps))


def legacy():
    rows, cases, groups, stages = [], {}, {}, Counter()
    for path, digest in FINALS.items():
        summary = json.loads(pinned(ROOT / path, digest))
        check(summary["base"] == "105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d"
              and summary["resolved"] == "853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f"
              and summary["all_valid"] == 4)
        slots = {r["qid"]: r for r in summary["slots"].values()}
        group = []
        previous = 0
        for qid in summary["order"]:
            s = slots[qid]
            public = (ROOT / path).parent / "r2-first" / qid / "public"
            lock = json.loads(pinned(public / "settled.lock", s["seal"]))
            check(lock["qid"] == qid and lock["git"] == summary["base"] and lock["export"] == s["export"])
            pinned(public / "answers.jsonl", lock["export"])
            bill = json.loads(pinned(public / "bill.json", lock["bill"]))
            check(bill["qid"] == qid and not bill["first"] and qid not in cases
                  and bill["usage"] == lock["usage"] == s["usage"] and not bill["usage"]["unknown"]
                  and lock["elapsed"] == s["latency"] and not lock["errors"])
            calls = bill["calls"]
            stages.update(lock["stages"])
            check(all(r["status"] == 200 and r["finish"] == "stop" for r in calls.values()))
            writer = [calls[f"W{i}"] for i in range(1, 5)]
            check([r["step"] for r in writer] == ["write", "complete", "local", "whole"]
                  and lock["reason"] == "delivered" and len(calls) == lock["usage"]["attempts"])
            check(all(a["at"] + a["seconds"] <= b["at"] for a, b in zip(writer, writer[1:])))
            for model, totals in bill["usage"]["by_model"].items():
                model_rows = [r for r in calls.values() if r["model"] == model]
                check(tokens(model_rows) == {key: totals[key] for key in tokens(model_rows)})
            span = writer[-1]["at"] - writer[0]["at"] + writer[-1]["seconds"]
            gap = s["cold_to_export"] - previous - s["latency"]
            cases[qid] = dict(**tokens(calls.values()), elapsed_s=s["latency"], outside_before_s=gap,
                              writer_span_s=span, scope_fallback=lock["scope_fallback"],
                              inferred=infer_pairs(calls, lock["stages"]))
            previous = s["cold_to_export"]
            group.extend(calls.values())
        check(previous == summary["cold_to_valid_s"] and all(
            v == summary["usage"][k] for k, v in tokens(group).items()))
        groups[summary["group"]] = dict(cold_s=previous, ready_s=summary["ready_s"],
                                        close_s=summary["teardown_s"], **tokens(group))
        rows.extend(group)
    by_model = {}
    for model in sorted({r["model"] for r in rows}):
        own = [r for r in rows if r["model"] == model]
        by_model[model] = dict(all=tokens(own), upstream=tokens([r for r in own if "step" not in r]),
                               max_prompt=max(r["prompt"] for r in own),
                               max_completion=max(r["completion"] for r in own))
    writer = {}
    for step in ("write", "complete", "local", "whole"):
        part = [r for r in rows if r.get("step") == step]
        writer[step] = dict(**tokens(part), elapsed_s=sum(r["seconds"] for r in part))
    inferred = {}
    if all(c["inferred"]["matches"] == 1 for c in cases.values()):
        for stage in ("read", "map"):
            inferred[stage] = {k: sum(c["inferred"][stage][k] for c in cases.values())
                               for k in ("attempts", "prompt", "completion")}
    span = sum(c["writer_span_s"] for c in cases.values())
    qwen = writer["write"]["elapsed_s"] + writer["complete"]["elapsed_s"]
    gpt = writer["local"]["elapsed_s"] + writer["whole"]["elapsed_s"]
    return dict(total=tokens(rows), groups=groups, cases=cases, by_model=by_model, writer=writer,
                stage_events=stages, sum_writer_span_s=span, writer_gap_s=span - qwen - gpt,
                writer_qwen_no_request_s=span - qwen, writer_gpt_no_request_s=span - gpt,
                cold_s=sum(r["cold_s"] for r in groups.values()),
                sum_elapsed_s=sum(c["elapsed_s"] for c in cases.values()),
                inferred_only=inferred)


def timeline(rows):
    edges = sorted([(r["sent"], 1) for r in rows] + [(r["end"], -1) for r in rows])
    width, last = 0, edges[0][0]
    seconds = Counter()
    for at, change in edges:
        seconds[width] += at - last
        width += change
        last = at
    check(width == 0 and min(seconds) >= 0)
    span = last - edges[0][0]
    return dict(span_s=span, peak=max(seconds), mean=sum(k * t for k, t in seconds.items()) / span,
                idle_s=seconds[0], one_s=seconds[1], at_64_s=seconds[64],
                sum_queue_s=sum(r["sent"] - r["start"] for r in rows))


def a0(ids):
    summary = json.loads(pinned(A0 / "summary.json",
                                "8eaa6a44249c7c098db9c43efc549e2075bb7082429c40db57185f66bf766a1b"))
    rows = [json.loads(b) for b in pinned(A0 / "ledger.jsonl",
            "627c35bc1747c480ce41dbfdc524979ff61acbea0eb777933f0dace58245a798").splitlines()]
    check(summary["completed"] == len(ids) and {r["qid"] for r in rows} == set(ids)
          and all(r["start"] <= r["sent"] <= r["end"] for r in rows))
    usage = summary["usage"]
    failures = [r for r in rows if not r["ok"]]
    check(len(rows) == usage["calls"] + usage["failed_attempts"]
          and len(failures) == usage["failed_attempts"]
          and all(r["tag"] == "verify" and r["finish"] == "length" for r in failures)
          and all(sum(r[k] for r in rows) == usage[k] for k in ("prompt_tokens", "completion_tokens")))
    return dict(attempts=len(rows), usage=usage, batch_s=summary["batch_wall_s"],
                process_s=summary["process_start_to_end_s"], mean_latency_s=summary["latency_mean_s"],
                q_latency_s=summary["latency_s"], failed_decode=sum(r["completion_tokens"] for r in failures),
                all=timeline(rows), stages={tag: timeline([r for r in rows if r["tag"] == tag])
                                           for tag in usage["by_stage"]},
                verify_only_tail_s=max(r["end"] for r in rows) -
                                   max(r["end"] for r in rows if r["tag"] != "verify"))


if __name__ == "__main__":
    old = legacy()
    print(json.dumps(dict(legacy=old, a0=a0(old["cases"])), indent=2, allow_nan=False))
