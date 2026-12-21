"""Offline O/P assembly only. No labels, judge, reader staging, promotion or unlock.

API: assemble(receipt_path, receipt_sha256, out, *, registry=B1, public=OUTPUT,
verify=False). Use an independently trusted SHA of the entire private receipt JSON:

  {"benchmark":"<LOCK>", "shards":"<public/shards.lock SHA256>",
   "runner":{"upstream":"<exact source plan.code>","writer":"<exact writer plan.code>"},
   "groups":{"part1":{"source":"/absolute/upstream", "writer":"/absolute/writer",
             "original":"<original.lock SHA256>","summary":"<original_summary.json SHA256>",
             "plan":"<writer plan.json SHA256>","complete":"<complete.lock SHA256>"}, ...}}

Supply part1+part2+part3, sample, or both; use the same runner pins across panels.
All SHA pins above cover exact file bytes. In particular original_summary.json is NOT
covered by original.lock. The top-level receipt must be pinned outside this program.
The two plan.code values are checked as exact JSON (string or code map); plans report
identities, they cannot prove what executed. Token counts are pinned self-reports, not
an independent service meter. Source usage is shared once; writer physical and logical
are separate increments, never added together. Missing usage blocks exact totals.
Never combine the sample and confirm denominators.

Requires d70363e's b1_intake.py with this mechanical extraction after line 69:
    return _intake_questions(source,writer,pin,upstream,plan,questions,dev=dev)
def _intake_questions(source,writer,pin,upstream,plan,questions,*,dev):
    # unchanged lines 70-119, starting at seal=load(...)
Only replace the whole-batch input check: the public dispatch is proven below.
Use python -m scripts.b1_release RECEIPT SHA256 NEW_OUT [--verify]. The administrator
alone keeps the output: ROLE/{O,P}/answers.jsonl, ROLE/{panel,cost}.lock,
confirm/audit{1,2}/legacy.json and release.lock. Pin SHA256 of release.lock externally.
"""
import argparse
from collections import Counter
import os
from pathlib import Path
import re

from medharness import benchmark_metrics as bm
from scripts import b1_intake as intake
from scripts.b1_shards import OUTPUT, PARTS
from scripts.benchmark_registry import check, encode, index, publish, sha, unpack


ROLES = {"confirm": PARTS, "sample": [("sample", 0, 6)]}
ARMS = ("O", "P")
ORDER = "MH-B1-dispatch-v1|<exact text> SHA256, id tie-break; samples in original order"
UNITS = ("attempts", "prompt_tokens", "completion_tokens")
PHYSICAL = ("attempts", "dispatch_attempts", "prompt", "completion", "errors", "reserved", "unknown_usage", "context_skips")
LOGICAL = (*UNITS, "missing_usage")


def _pin(value):
    check(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value), "invalid SHA-256 pin")
    return value


def _bytes(path, pin):
    check(path.is_file() and not path.is_symlink(), "missing or linked input")
    raw = path.read_bytes()
    check(sha(raw) == _pin(pin), "input drift: " + path.name)
    return raw


def _lock(obj):
    return (bm._json(dict(obj, sha256=bm._digest(obj))) + "\n").encode()


def _ordered(questions, prefix):
    return sorted(questions, key=lambda q: (sha((prefix + q["info_need"]).encode()), q["info_need_id"]))


def _dispatch(registry, public, manifest, receipt):
    dispatch = intake.load(public / "shards.lock", _pin(receipt["shards"]))
    check(dispatch["benchmark"] == receipt["benchmark"] == intake.LOCK and dispatch["order"] == ORDER,
          "benchmark or public dispatch mismatch")
    check(set(dispatch["groups"]) == {k for parts in ROLES.values() for k, _, _ in parts}, "public shard roster")
    canonical, chunks, seen = {}, {}, set()
    for role, parts in ROLES.items():
        batch = manifest["batches"][role]
        name = role + "/questions.jsonl"
        check(batch["questions_sha256"] == manifest["files"][name], "conflicting canonical hashes")
        rows = unpack(_bytes(registry / name, batch["questions_sha256"]))
        ids = list(index(rows, "info_need_id"))
        check(len(rows) == batch["questions"] == parts[-1][2] and not seen.intersection(ids), "panel size or overlap")
        check(all(set(q) == {"info_need_id", "info_need"} for q in rows), "non-public question fields")
        canonical[role] = ids
        seen.update(ids)
        ordered = _ordered(rows, "MH-B1-dispatch-v1|") if role == "confirm" else rows
        for key, start, end in parts:
            chunk = ordered[start:end]
            body = encode(chunk)
            check(dispatch["groups"][key] == dict(batch=role, n=end-start, sha256=sha(body)), "wrong public map")
            check(_bytes(public / key / "questions.jsonl", sha(body)) == body, "dispatch changed")
            chunks[key] = chunk
        if role == "confirm":
            name = "confirm/independent-audit.jsonl"
            audit = [q["info_need_id"] for q in _ordered(rows, "MH-B1-audit-v1|")[:12]]
            check(_bytes(registry / name, manifest["files"][name]) == encode([dict(qid=q) for q in audit]),
                  "changed independent audit")
    return canonical, chunks, audit


def _counters(obj, fields):
    check(all(k in obj and type(obj[k]) is int and obj[k] >= 0 for k in fields), "missing or invalid cost")
    return {k: obj[k] for k in fields}


def _sum(costs):
    total = Counter()
    for cost in costs:
        total.update(cost)
    return dict(total)


def _usage(attempts, obj):
    return dict(attempts=attempts, prompt_tokens=obj["prompt"], completion_tokens=obj["completion"])


def _observed(summary, physical, stats):
    upstream = summary["cost"]
    attempts = _counters(upstream, ["attempts"])["attempts"]
    meter = upstream["metered"]
    finishes = _counters(meter, [k for k in meter if k.startswith("finish_")])
    _counters(meter, ["prompt", "completion"])
    # Exhausting a completion budget is a real, billed outcome, not an unfinished call.
    check(sum(finishes.values()) == attempts, "unreconciled finish bins")
    for row in (meter, upstream):
        check(not any(v for k, v in row.items() if any(flag in k for flag in
                      ("unknown", "missing_usage", "unfinished", "unclosed"))), "unknown upstream usage")
    physical = _counters(physical, PHYSICAL)
    logical = _counters(stats["logical"]["P"], LOGICAL)
    check(physical["attempts"] == sum(stats["calls"].values()), "physical calls")
    check(not physical["unknown_usage"] and not logical["missing_usage"], "unknown writer usage")
    return dict(shared=_usage(attempts, meter), finishes=finishes, writer_physical=physical,
                writer_logical=logical, calls=stats["calls"])


def _costs(parts):
    totals = {k: _sum(part[k] for part in parts.values()) for k in next(iter(parts.values()))}
    shared, writer, extra = (totals[k] for k in ("shared", "writer_physical", "writer_logical"))
    physical = _sum([shared, _usage(writer["attempts"], writer)])
    candidate = _sum([shared, _counters(extra, UNITS)])
    o = shared["prompt_tokens"] + shared["completion_tokens"]
    p = candidate["prompt_tokens"] + candidate["completion_tokens"]
    return dict(basis="pinned runner reports; not independently metered", physical=physical,
                logical=dict(O=shared, P=candidate), logical_tokens_P_over_O=p/o if o else None,
                by_shard=parts, **totals)


def _shard(key, receipt, questions):
    entry = receipt["groups"][key]
    check(set(entry) == {"source", "writer", "original", "summary", "plan", "complete"}, "invalid receipt fields")
    source, writer = Path(entry["source"]), Path(entry["writer"])
    check(all(d.is_absolute() and d.is_dir() and not d.is_symlink() for d in (source, writer)), "invalid roots")
    check(_bytes(source / "questions.jsonl", sha(encode(questions))) == encode(questions), "different input")
    original, plan, complete = (_pin(entry[k]) for k in ("original", "plan", "complete"))
    summary = intake.load(source / "original_summary.json", _pin(entry["summary"]))
    spec = intake.load(writer / "plan.json", plan)
    upstream = intake.load(source / "plan.json", _pin(spec["up_plan"]))
    reported = dict(upstream=upstream["code"], writer=spec["code"])
    check(all(isinstance(code, (dict, str)) and code for code in reported.values()) and
          bm._json(reported) == bm._json(receipt["runner"]), "runner drift")
    ledger = intake.load(source / "original.lock", original)
    seal = intake.load(writer / "complete.lock", complete)
    result = intake.load(writer / "results.lock", _pin(seal["results.lock"]))
    for record in result["records"].values():
        check(all(re.fullmatch(r"[^./]+\.[^/]+", label) for label in record["calls"]), "invalid call address")
    check(result["physical"]["reserved"] == sum(r["reserved"] for r in result["records"].values()),
          "writer reservation mismatch")
    packet, stats, files = intake._intake_questions(source, writer, complete, original, plan, questions, dev=False)
    check(packet["signed"] == dict(upstream=original, plan=plan, results=seal["results.lock"], complete=complete,
                                   answers=result["answers"], benchmark=intake.LOCK), "unbound intake")
    run = source / "original/run"
    errors = index(unpack(_bytes(run / "errors.jsonl", ledger["run/errors.jsonl"])), "qid")
    config = intake.load(run / "manifest.json", _pin(ledger["run/manifest.json"]))
    check(config["n"] == len(questions) and config["errors"] == len(errors) and
          errors.keys() <= index(questions, "info_need_id").keys(), "failure roster")
    lines = {}
    for arm in ARMS:
        body = _bytes(files[arm], result["answers"][arm])
        lines[arm] = body.splitlines(keepends=True)
        check(len(lines[arm]) == len(questions) and all(line.endswith(b"\n") for line in lines[arm]),
              "need one intact newline-terminated JSONL record per question")
    rows = {}
    for i, (q, view) in enumerate(zip(questions, packet["items"], strict=True), 1):
        qid = q["info_need_id"]
        check(view["question"] == q["info_need"] and set(view["arms"]) == set(ARMS), "wrong view")
        raw = {arm: lines[arm][i-1] for arm in ARMS}
        empty = []
        for arm, line in raw.items():
            obj = bm._loads(line.decode("utf-8"))
            meta = obj["metadata"]
            check((meta["info_need_id"], meta["info_need"]) == (qid, q["info_need"]), "misassigned answer")
            if not obj["sentences"]:
                empty.append(arm)
        if qid in errors:
            check("O" in empty, "missing failure placeholder")
        else:
            name = f"traces/{qid}.json"
            trace = intake.load(run / name, _pin(ledger["run/" + name]))
            check(trace["qid"] == qid and trace["question"] == q["info_need"], "trace identity")
        record = result["records"][str(i)]
        item = intake.load(writer / "items" / str(i) / "output.json", _pin(record["output"]))
        outcome = item["candidates"]["P"]["outcome"]
        check(type(outcome["fallback"]) is bool and outcome["fallback"] == (qid in stats["fallbacks"]["P"]),
              "fallback mismatch")
        item_cost = outcome["logical_cost"]
        if record["calls"]:
            _counters(item_cost, UNITS)  # a missing item cannot be masked by the aggregate
        _counters(item_cost, [k for k in LOGICAL if k in item_cost])
        rows[qid] = (raw, view, dict(qid=qid, shard=key, index=i, failed=qid in errors, empty=empty,
                                    fallback=outcome["fallback"], reason=outcome["reason"],
                                    sha256={a: sha(raw[a]) for a in ARMS}))
    costs = _observed(summary, result["physical"], stats)
    return rows, costs, dict(packet["signed"], summary=entry["summary"], up_plan=spec["up_plan"],
                             questions=sha(encode(questions)))


def assemble(receipt_path, receipt_sha256, out, *, registry=intake.B1, public=OUTPUT, verify=False):
    """Validate every selected shard before publishing any file. Returns release.lock byte hash."""
    receipt = intake.load(Path(receipt_path), _pin(receipt_sha256))
    check(set(receipt) == {"benchmark", "shards", "runner", "groups"}, "receipt schema")
    check(receipt["benchmark"] == intake.LOCK, "benchmark drift")
    manifest = intake.load(registry / "manifest.json", intake.LOCK)
    orders, chunks, audit = _dispatch(registry, public, manifest, receipt)
    keys = set(receipt["groups"])
    check(keys in (set(chunks), set(chunks) - {"sample"}, {"sample"}), "partial or unknown release panel")
    files = {}
    for role, parts in ROLES.items():
        if parts[0][0] not in keys:
            continue
        rows, costs, signed = {}, {}, {}
        for key, _, _ in parts:
            data, costs[key], signed[key] = _shard(key, receipt, chunks[key])
            check(not rows.keys() & data.keys(), "duplicate shard member")
            rows.update(data)
        order = orders[role]
        check(set(order) == rows.keys(), "release denominator")
        mapped = [rows[q][2] for q in order]
        failed = [r["qid"] for r in mapped if r["failed"]]
        fallbacks = dict(O=[], P=[r["qid"] for r in mapped if r["fallback"]])
        answers = {}
        for arm in ARMS:
            body = b"".join(rows[q][0][arm] for q in order)
            files[f"{role}/{arm}/answers.jsonl"] = body
            answers[arm] = sha(body)
        cost_body = files[f"{role}/cost.lock"] = _lock(_costs(costs))
        panel = dict(role=role, benchmark=intake.LOCK, receipt=receipt_sha256, questions=manifest["batches"][role]["questions_sha256"],
                     n=len(order), rows=mapped, signed=signed, answers=answers, costs=sha(cost_body),
                     failures=failed, fallbacks=fallbacks)
        if role == "confirm":
            panel["audit"] = [audit[:6], audit[6:]]
            for group, ids in enumerate(panel["audit"], 1):
                packet = dict(items=[rows[q][1] for q in ids], signed=dict(benchmark=intake.LOCK, answers=answers,
                              receipt=receipt_sha256, group=group, order=sha(encode([dict(qid=q) for q in ids]))))
                files[f"confirm/audit{group}/legacy.json"] = (bm._json(packet) + "\n").encode()
        files[f"{role}/panel.lock"] = _lock(panel)
    files["release.lock"] = _lock(dict(receipt=receipt_sha256, benchmark=intake.LOCK, shards=receipt["shards"],
                                      runner=receipt["runner"], files={k: sha(v) for k, v in files.items()}))
    publish(files, Path(out), verify=verify)
    return sha(files["release.lock"])


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("receipt_path", type=Path)
    parser.add_argument("receipt_sha256")
    parser.add_argument("out", type=Path)
    parser.add_argument("--registry", type=Path, default=intake.B1)
    parser.add_argument("--public", type=Path, default=OUTPUT)
    parser.add_argument("--verify", action="store_true")
    print(assemble(**vars(parser.parse_args())))
