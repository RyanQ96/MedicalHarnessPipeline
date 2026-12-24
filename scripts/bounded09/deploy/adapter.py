"""Single-use toy intake -> authority -> pinned V3 child -> independent offline verification."""

import time

T0 = time.monotonic_ns()
import argparse
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import policy as p
from policy import c
import controller
import receiver
import wire
import safety
from safety import lifecycle


def persist(meter, out, name, obj):
    meter.charge(name, len(c.encode(obj)) + 1)
    return c.seal(out / name, obj)


def append(meter, log, row):
    data = c.encode(row) + b"\n"
    meter.charge(Path(log.name).name, len(data))
    c.need(log.write(data) == len(data), "journal_short")
    os.fsync(log.fileno())


def check_post(m, out, intent, frame, grants, posted):
    t = frame["item"]
    k = t["key"]
    i = t["index"]
    c.need(
        frame["scope"] == intent
        and frame["run"] == m.run
        and frame["op"] == "post"
        and k not in posted
        and grants.get(k) == t
        and c.integer(i)
        and 1 <= i <= m.max_calls,
        "unbound_post",
    )
    name = out / "batch" / "public" / f"{i:05}.request"
    c.need(name.parent.resolve() == name.parent, "public_path")
    size, sha, raw = p.bounded(name, 128 * 1024, True)
    c.need(
        sha == t["request"] and c.pin(frame["proof"]) == c.pin(wire.proof(intent, t, size)),
        "post_binding",
    )
    body = c.parse(raw)
    c.need(
        body["model"] == c.MODEL
        and body["chat_template_kwargs"] == {"enable_thinking": False}
        and body["max_tokens"] == c.CAP[t["stage"]]
        and body["temperature"] == body["seed"] == 0
        and sum(len(v["content"].encode()) for v in body["messages"]) == t["message_bytes"],
        "route",
    )


def pump(m, out, intent, x, meter, msha):
    a = c.Authority(m)
    posted = {}
    problems = []
    seq = 0
    proc = None
    start = time.monotonic_ns()
    gate = safety.Gate(m, intent, x)

    def fail(code):
        gate.stop(code)
        a.first = a.first or code
        problems.append(code)

    def reason(exc):
        return str(exc) if type(exc) is c.Error else type(exc).__name__

    try:
        with (out / "permits.jsonl").open("xb", buffering=0) as log, (out / "posts.jsonl").open(
            "xb", buffering=0
        ) as posts:
            c.need(x["fault"] != "late" and start < m.expires, "deadline")
            if x["fault"] == "log":
                # Exercise a proposed over-budget write without creating a large object or losing the failure reserve.
                try:
                    p.Meter(m).charge("lifecycle.json", x["resources"]["limits"]["log"][1] + 1)
                except c.Error:
                    raise c.Error("log_quota") from None
                raise c.Error("unbounded_log")
            env = dict(
                CUDA_VISIBLE_DEVICES="",
                HF_HUB_OFFLINE="1",
                TRANSFORMERS_OFFLINE="1",
                HF_HUB_DISABLE_TELEMETRY="1",
                DO_NOT_TRACK="1",
                TOKENIZERS_PARALLELISM="false",
                OMP_NUM_THREADS="1",
                LANG="C.UTF-8",
                HOME=str(out),
                PATH="/usr/bin:/bin",
                TOY_INTENT=intent,
            )
            proc = subprocess.Popen(
                [sys.executable, "-IBu", str(p.HERE / "child.py")],
                cwd=out,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )

            def send(obj):
                data = c.encode(obj) + b"\n"
                c.need(time.monotonic_ns() < m.expires, "deadline")
                c.need(proc.stdin.write(data) == len(data), "ack")

            send(dict(manifest=m.spec(), parent=os.getpid(), manifest_sha=msha))
            for f in controller.events(m, proc):
                now = time.monotonic_ns()
                post = f["op"] == "post"
                item = f["item"]
                key = item["key"]
                check = None
                try:
                    c.need(not a.first and now < m.expires, "latched_or_expired")
                    c.need(
                        f["scope"] == intent and c.integer(f["seq"]) and f["seq"] == seq,
                        "scope_sequence",
                    )
                    if post:
                        c.need(a.active.get(item["qid"]) == key, "inactive_post")
                        check_post(m, out, intent, f, a.grants, posted)
                        # Fixture-only refusal point: never pretend a real hardware check occurred.
                        check = gate.once(f, now)
                        posted[key] = now
                    elif f["op"] == "abort":
                        raise c.Error(
                            f["reason"]
                            if f["reason"] in ("duplicate_or_invalid_header", "archive_write")
                            else "child_abort"
                        )
                    else:
                        if f["op"] != "permit":
                            c.need(key in posted, "completion_without_post")
                        a.check(f, now)
                except BaseException as e:
                    fail(reason(e))
                row = dict(frame=f, at_ns=now, accepted=not a.first, first=a.first)
                if post:
                    row["prepost"] = check
                append(meter, posts if post else log, row)
                if post:
                    send({"post": c.pin(f) if not a.first else None})
                else:
                    send(dict(seq=seq, grant=c.pin(f) if not a.first else None))
                    seq += 1
            proc.wait(timeout=max(0.001, (m.expires - time.monotonic_ns()) / c.NS))
    except BaseException as e:
        fail("deadline" if isinstance(e, subprocess.TimeoutExpired) else reason(e))
    finally:
        if proc is not None:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            proc.stdin.close()
            proc.stdout.close()
            if proc.returncode != 0:
                fail("archive_write" if proc.returncode == 73 else "child_exit")
        if a.active:
            fail("open_grant")
        if time.monotonic_ns() >= m.expires:
            fail("deadline")
    return dict(
        manifest_sha=msha,
        run=m.run,
        start_ns=start,
        exit_ns=time.monotonic_ns(),
        first=a.first,
        problems=problems,
        rc=proc.returncode if proc else None,
        granted=len(a.grants),
        reserved=a.reserved,
        closed=len(a.finished),
        peak=a.peak,
        unknown_grants=sorted(a.active.values()),
        post_count=len(posted),
        journal_sha=p.bounded(out / "permits.jsonl", 4 * p.M)[1],
        post_sha=p.bounded(out / "posts.jsonl", 4 * p.M)[1],
        intent=intent,
    )


def replay_posts(m, out, intent, parent):
    permits = receiver.lines(out / "permits.jsonl")
    posts = receiver.lines(out / "posts.jsonl")
    c.need(
        len(permits) <= 2 * m.max_calls + 1
        and len(posts) <= m.max_calls
        and parent["intent"] == intent
        and p.bounded(out / "posts.jsonl", 4 * p.M)[1] == parent["post_sha"]
        and p.bounded(out / "permits.jsonl", 4 * p.M)[1] == parent["journal_sha"],
        "journal_scope",
    )
    grants, done = receiver.replay_journal(m, parent, permits)
    c.need(all(r["frame"]["scope"] == intent for r in permits), "foreign_intent")
    posted = {}
    prior = parent["start_ns"]
    denied = False
    for r in posts:
        f = r["frame"]
        key = f["item"]["key"]
        seq = f["seq"]
        at = r["at_ns"]
        c.need(
            not denied
            and prior <= at <= parent["exit_ns"]
            and 0 < seq <= len(permits)
            and permits[seq - 1]["frame"]["op"] == "permit"
            and permits[seq - 1]["frame"]["item"] == f["item"]
            and permits[seq - 1]["accepted"]
            and permits[seq - 1]["at_ns"] <= at
            and (seq == len(permits) or at <= permits[seq]["at_ns"]),
            "post_order",
        )
        prior = at
        check_post(m, out, intent, f, {key: grants[key][0]}, posted)
        c.need(
            r["prepost"] == (safety.prepost(intent, f, at) if r["accepted"] else None),
            "prepost_coverage",
        )
        if r["accepted"] is False:
            c.need(
                r["first"] == parent["first"] and bool(r["first"]) and seq == len(permits),
                "refusal_order",
            )
            denied = True
            continue
        c.need(r["accepted"] is True and r["first"] is None and at < m.expires, "post_denial")
        posted[key] = at
    c.need(
        len(posted) == parent["post_count"]
        and all(k in posted and posted[k] <= t for k, (_, t) in done.items()),
        "post_coverage",
    )
    return dict(
        grants=len(grants),
        posts=len(posted),
        closed=len(done),
        unknown=len(grants) - len(done),
        reserved=parent["reserved"],
        known_generated=sum(f["completion"] for f, _ in done.values()),
        generated=(
            sum(f["completion"] for f, _ in done.values()) if len(grants) == len(done) else None
        ),
        unposted=sorted(set(grants) - set(posted)),
        unclosed=sorted(set(posted) - set(done)),
    )


def inspect(m, out, intent, x, stamp):
    c.need(p.intake(m.run, intent) == x and m == p.manifest(x, m.origin_ns), "external_plan")
    inv = p.inventory(out, m)
    parent = receiver.load(out / "parent.json")
    life = receiver.load(out / "lifecycle.json")
    c.need(life == lifecycle(parent, x["fault"]) and parent["exit_ns"] <= stamp, "lifecycle")
    report = receiver.inspect(
        out, receiver.digest(out / "manifest.json"), receiver.digest(out / "parent.json")
    )
    c.need(c.pin(report) == c.pin(receiver.load(out / "result.json")), "result_replay")
    counts = replay_posts(m, out, intent, parent)
    errors = list(report["problems"])
    if report["valid"] != m.n:
        errors.append("invalid_export")
    errors.extend(safety.assess(life, parent))
    if report.get("worker_peak_rss_kib", 0) * 1024 > x["resources"]["ram"]["worker"]:
        errors.append("worker_rss")
    if stamp >= m.expires:
        errors.append("deadline")
    if report["cpu_complete"]:
        c.need(
            c.integer(report.get("worker_peak_rss_kib")) and report["worker_peak_rss_kib"] > 0,
            "worker_peak_unknown",
        )
    ok = (
        report["cpu_complete"]
        and counts["grants"] == counts["posts"] == counts["closed"] == report["calls"]
        and not errors
        and x["fault"] == "none"
    )
    return dict(
        run=m.run,
        intent=intent,
        n=m.n,
        origin_ns=m.origin_ns,
        stamp_ns=stamp,
        inventory=inv,
        counts=counts,
        valid=report["valid"],
        first=report["first"] or next(iter(errors), None),
        errors=errors,
        cleanup=life,
        fixture_complete=ok,
        live=False,
        service_measured=False,
        within_60s=False,
        blocked=p.BLOCKED,
    )


def execute(run, intent, start):
    x = p.intake(run, intent)
    m = p.manifest(x, start)
    out = p.location(run)
    out.mkdir(mode=0o700)
    meter = p.Meter(m)
    msha = persist(meter, out, "manifest.json", m.spec())
    parent = pump(m, out, intent, x, meter, msha)
    psha = persist(meter, out, "parent.json", parent)
    persist(meter, out, "lifecycle.json", lifecycle(parent, x["fault"]))
    p.inventory(out, m)
    result = receiver.inspect(out, msha, psha)
    persist(meter, out, "result.json", result)
    record = inspect(m, out, intent, x, time.monotonic_ns())
    # Includes our own acceptance work up to receipt serialization; does not bound fsync latency.
    record["stamp_ns"] = time.monotonic_ns()
    if record["stamp_ns"] >= m.expires and "deadline" not in record["errors"]:
        record["errors"].append("deadline")
        record["first"] = record["first"] or "deadline"
        record["fixture_complete"] = False
    sha = persist(meter, out, "accept.json", record)
    return dict(
        run=run,
        intent=intent,
        receipt=sha,
        fixture_complete=record["fixture_complete"],
        first=record["first"],
        counts=record["counts"],
        valid=record["valid"],
        live=False,
        within_60s=False,
    )


def verify(run, intent, receipt):
    x = p.intake(run, intent)
    out = p.location(run)
    c.need(out.resolve() == out, "scope")
    _, actual, data = p.bounded(out / "accept.json", 8 * p.M, True)
    c.need(actual == receipt, "external_receipt")
    prior = c.parse(data)
    m = p.manifest(x, prior["origin_ns"])
    c.need(c.pin(p.inventory(out, m)) == c.pin(prior["inventory"]), "archive_drift")
    c.need(
        c.pin(m.spec()) == c.pin(c.parse(p.bounded(out / "manifest.json", p.CHUNK, True)[2])),
        "manifest",
    )
    now = inspect(m, out, intent, x, prior["stamp_ns"])
    c.need(c.pin(now) == c.pin(prior), "receipt_drift")
    return dict(consistent=True, **now)


def main():
    c.local_only()
    ap = argparse.ArgumentParser(allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    issue = sub.add_parser("issue-toy", allow_abbrev=False)
    issue.add_argument("--n", required=True, type=int)
    issue.add_argument("--deadline", type=int, default=120)
    issue.add_argument("--fault", choices=p.FAULTS, default="none")
    for op in ("exercise", "verify"):
        a = sub.add_parser(op, allow_abbrev=False)
        a.add_argument("--run", required=True)
        a.add_argument("--intent", required=True)
        if op == "verify":
            a.add_argument("--receipt", required=True)
    sub.add_parser("deployment-check")
    args = ap.parse_args()
    try:
        if args.cmd == "deployment-check":
            p.deployment()
        if args.cmd == "issue-toy":
            run, intent = p.issue(args.n, args.deadline, args.fault)
            data = dict(run=run, intent=intent, live=False)
        elif args.cmd == "exercise":
            data = execute(args.run, args.intent, T0)
        else:
            data = verify(args.run, args.intent, args.receipt)
        print(c.encode(data).decode())
        return 0 if data.get("fixture_complete", True) else 2
    except Exception as e:
        print(
            c.encode(
                dict(
                    live=False,
                    fixture_complete=False,
                    refused=str(e) if type(e) is c.Error else type(e).__name__,
                )
            ).decode()
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
