"""Independent CPU receipt verifier. Reconstruct permit ordering, event binding and exports, never self-authorize."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as c


def raw(path):
    c.need(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1, "nonregular")
    return path.read_bytes()


def load(p):
    return c.parse(raw(p))


def lines(p):
    return [c.parse(b) for b in raw(p).splitlines()]


def digest(p):
    return c.sha(raw(p))


def peak(spans, limit):
    high = active = 0
    for _, delta in sorted(
        (t, sign) for start, end in spans for t, sign in ((start, 1), (end, -1))
    ):
        active += delta
        high = max(high, active)
        c.need(0 <= active <= limit, "peak")
    c.need(active == 0, "unbalanced")
    return high


def replay_journal(m, parent, journal):
    # Separate from Authority.check: never accept parent counters as proof of grants.
    grants = {}
    done = {}
    paths = defaultdict(list)
    active = {}
    total = 0
    high = 0
    failed = False
    prior = parent["start_ns"]
    binding = c.pin(m.spec())
    for seq, row in enumerate(journal):
        f = row["frame"]
        item = f["item"]
        k = item["key"]
        q = item["qid"]
        stage = item["stage"]
        c.need(
            f["seq"] == seq
            and f["manifest"] == binding
            and f["run"] == m.run
            and prior <= row["at_ns"] <= parent["exit_ns"],
            "ipc_order",
        )
        prior = row["at_ns"]
        if row["accepted"] is False:
            c.need(not failed and parent["first"] == row["first"] and bool(row["first"]), "denial")
            failed = True
            continue
        c.need(
            row["accepted"] is True and not failed and row["first"] is None and prior < m.expires,
            "latched",
        )
        c.need(
            q in m.ids
            and k == f"{item['batch']}-{item['index']}"
            and item["model"] == c.MODEL
            and stage in c.STAGES
            and item["cap"] == c.CAP[stage],
            "binding",
        )
        if f["op"] == "permit":
            paths[q].append(stage)
            total += item["cap"]
            c.need(
                k not in grants
                and q not in active
                and item["ordinal"] == len(paths[q])
                and len(paths[q]) <= 7
                and any(tuple(paths[q]) == v[: len(paths[q])] for v in c.ROUTES)
                and sum(c.CAP[s] for s in paths[q]) <= 3584,
                "permit_route",
            )
            active[q] = k
            grants[k] = (item, prior)
            high = max(high, len(active))
            c.need(high <= 4, "permit_width")
        else:
            c.need(
                f["op"] == "complete"
                and k not in done
                and active.pop(q, None) == k
                and grants[k][0] == item
                and f["stop"] is True
                and 0 < f["completion"] <= item["cap"]
                and 0 < f["prompt"] <= 32768 - item["cap"],
                "completion",
            )
            done[k] = (f, prior)
    c.need(
        len(grants) == parent["granted"] <= m.max_calls
        and total == parent["reserved"] <= m.max_tokens
        and len(done) == parent["closed"]
        and parent["peak"] == high
        and sorted(active.values()) == parent["unknown_grants"],
        "permit_counts",
    )
    return grants, done


def ledger(m, out, report, grants, done):
    from scripts.batch04 import dispatch, metrics
    from medharness import export

    b = out / "batch"
    meta = load(b / "batch.json")
    stats = load(b / "metrics.json")
    child = load(out / "child.json")
    c.need(
        child["manifest"] == c.pin(m.spec())
        and child["run"] == m.run
        and child["acks"] == len(grants) + len(done)
        and not child["denied"],
        "child_authority",
    )
    c.need(
        m.origin_ns <= child["runner_ns"] < child["done_ns"] < m.expires
        and meta["external_start"] is True
        and abs(meta["pre_runner_s"] - (child["runner_ns"] - m.origin_ns) / c.NS) < 1e-6,
        "cold_clock",
    )
    c.need(
        meta["ids"] == list(m.ids)
        and meta["mode"] == "synthetic"
        and meta["admission"] == "qwen"
        and meta["fatal"] is None
        and meta["limits"]
        == dict(workers=6, queue=32, wait_s=900, budget=7, **{c.MODEL: 4, dispatch.GPT: 0}),
        "batch_contract",
    )
    c.need(
        meta["input_sha256"] == c.sha(dispatch.encode(m.rows).encode())
        and meta["config_sha256"] == c.sha(dispatch.encode(c.config()).encode()),
        "batch_input",
    )
    c.need(
        set(meta["digests"])
        == {"questions.jsonl", "requests.jsonl", "answers.jsonl", "errors.jsonl"},
        "files",
    )
    for name, h in meta["digests"].items():
        c.need(digest(b / name) == h, "file_digest")
    c.need(
        digest(b / "public/index.json") == meta["public"]["index_sha256"]
        and meta["public"]["complete"] is True,
        "archive_hash",
    )
    index = load(b / "public/index.json")
    tickets = index["tickets"]
    traces = index["traces"]
    c.need(
        index["batch"] == meta["batch"]
        and len(tickets) == len(grants) == len(done) == meta["public"]["tickets"]
        and len(traces) == m.n
        and [t["qid"] for t in traces] == list(m.ids),
        "inventory_size",
    )
    c.need(
        stats == metrics.replay(b)
        and stats["within_60s"] is None
        and stats["questions"] == m.n
        and stats["batch_wall_s"] == meta["batch_wall_s"],
        "metrics",
    )
    ev = lines(b / "requests.jsonl")
    qs = lines(b / "questions.jsonl")
    answers = lines(b / "answers.jsonl")
    errors = lines(b / "errors.jsonl")
    c.need(
        len(qs) == len(answers) == m.n
        and errors == [q for q in qs if q["error"]]
        and [q["qid"] for q in qs] == list(m.ids),
        "questions",
    )
    wall = meta["batch_wall_s"]
    c.need(0 < wall <= (child["done_ns"] - m.origin_ns) / c.NS + 1e-6, "wall")
    buckets = defaultdict(list)
    byq = defaultdict(list)
    prior = 0
    model_spans = []
    all_ids = set()
    response_ids = set()
    allowed = {"index.json"}
    for e in ev:
        c.need(
            e["batch"] == meta["batch"]
            and e["qid"] in m.ids
            and prior <= e["at"] <= wall
            and e["model"] == c.MODEL,
            "event_scope",
        )
        prior = e["at"]
        buckets[e["index"]].append(e)
    c.need(
        len(ev) == 3 * len(tickets) and set(buckets) == set(range(1, len(tickets) + 1)),
        "event_count",
    )
    for i, t in enumerate(tickets, 1):
        rows = buckets[i]
        k = t["ticket"]
        q = t["qid"]
        s = t["tag"].removeprefix("fast_")
        c.need(
            t["index"] == i
            and k == f"{meta['batch']}-{i}"
            and k not in all_ids
            and k in grants
            and k in done
            and all(
                t[a] is True for a in ("dispatched", "request_known", "usage_known", "replayable")
            ),
            "ticket",
        )
        all_ids.add(k)
        c.need(
            [x["event"] for x in rows] == ["submit", "dispatch", "finish"]
            and all(r[f] == t[f] for r in rows for f in dispatch.Ticket.__annotations__),
            "events",
        )
        f = rows[-1]
        grant, gts = grants[k]
        ack, ats = done[k]
        model_spans.append((rows[1]["at"], f["at"]))
        c.need(
            rows[1]["at"] - 1e-6
            <= (gts - m.origin_ns) / c.NS
            <= (ats - m.origin_ns) / c.NS
            <= f["at"] + 1e-6,
            "event_clock",
        )
        c.need(
            f["status"] == 200
            and f["finish"] == "stop"
            and f["error"] is None
            and f["prompt"] == ack["prompt"]
            and f["completion"] == ack["completion"]
            and f["response_sha256"] not in response_ids,
            "receipt",
        )
        response_ids.add(f["response_sha256"])
        req = f"{i:05d}.request"
        val = f"{i:05d}.json"
        allowed.update((req, val))
        request = raw(b / "public" / req)
        value = raw(b / "public" / val)
        expected = c.fields(
            dispatch.Ticket(**{a: t[a] for a in dispatch.Ticket.__annotations__}), request
        )
        c.need(
            grant == expected
            and c.sha(value) == t["value_sha256"] == ack["value"]
            and dispatch.public_only(c.parse(request))
            and dispatch.public_only(c.parse(value)),
            "public_binding",
        )
        byq[q].append((s, t, f, c.parse(value), rows[0]["at"]))
    c.need(
        {p.name for p in (b / "public").iterdir()} == allowed
        and {p.name for p in (b / "traces").iterdir()} == {q + ".json" for q in m.ids},
        "unindexed",
    )
    for i, (q, t, a) in enumerate(zip(qs, traces, answers, strict=True)):
        key, text = m.rows[i]
        rows = byq[key]
        path = tuple(x[0] for x in rows)
        previous = q["start_s"]
        c.need(
            q["slot"] == i
            and meta["pre_runner_s"]
            <= q["submitted_s"]
            <= q["start_s"]
            <= q["end_s"]
            <= q["delivered_s"]
            <= wall,
            "row_time",
        )
        c.need(
            q["attempts"] == len(rows) <= 7
            and sum(f["completion"] for _, _, f, _, _ in rows) <= 3584
            and c.is_prefix(path),
            "row_budget",
        )
        for j, (_, ticket, f, _, at) in enumerate(rows, 1):
            c.need(
                ticket["ordinal"] == j and previous <= at <= f["at"] <= q["end_s"],
                "per_question_order",
            )
            previous = f["at"]
        trace = b / "traces" / (key + ".json")
        c.need(t["state_known"] is True and digest(trace) == t["sha256"], "trace_pin")
        state = load(trace)
        c.need(
            state["qid"] == key and state["question"] == text and dispatch.public_only(state),
            "state",
        )
        events = [e for e in state["events"] if e.get("attempt")]
        summary = state["events"][-1]
        c.need(
            len(events) == len(rows)
            and summary["stage"] == "fast_summary"
            and summary["attempts"] == len(rows)
            and summary["status"] == q["fast_status"]
            and not summary["usage_unknown"]
            and not summary["incomplete"]
            and not q["incomplete"],
            "summary",
        )
        for e, (stage, u, f, value, _) in zip(events, rows, strict=True):
            attempt = e["attempt"]
            usage = e["usage"]
            c.need(
                e["stage"] == u["tag"]
                and attempt["stage"] == stage
                and usage["ticket"] == u["ticket"]
                and attempt["cap"] == c.CAP[stage]
                and attempt["request_sha256"] == u["request_sha256"]
                and e["result"] == value
                and all(
                    attempt[k] == usage[k] == f[k]
                    for k in ("prompt", "completion", "model", "finish")
                ),
                "trace_ticket",
            )
        c.need(
            a["metadata"]["info_need_id"] == key
            and a["metadata"]["info_need"] == text
            and not export.audit([a])["warnings"],
            "export_identity",
        )
        good = q["error"] is None
        if good:
            from scripts.batch04.runtime.pipeline import State

            obj = State(**{f: state[f] for f in State.__dataclass_fields__})
            c.need(
                path in c.ROUTES
                and q["fast_status"] == "delivered"
                and not summary["empty"]
                and summary["delivered"]
                and a["sentences"]
                and a["references"]
                and not export.verbatim_issues(obj)
                and export.render(obj, "toy", "bounded09") == a,
                "empty_or_unverifiable",
            )
        else:
            c.need(a == export.empty_row(key, text, "toy", "bounded09"), "failure_projection")
        report["slots"][i].update(
            status="delivered" if good else "failed",
            valid=good,
            attempts=len(rows),
            trace=t["sha256"],
            worker_s=q["end_s"] - q["start_s"],
            end_s=q["end_s"],
            start_s=q["start_s"],
            delivered_s=q["delivered_s"],
            error=q["error"],
            known_usage=True,
            generated=sum(r[2]["completion"] for r in rows),
        )
    report.update(
        worker_peak_rss_kib=child["worker_peak_rss_kib"],
        time_to_runner_s=meta["pre_runner_s"],
        first_worker_s=min(r["start_s"] for r in qs),
        last_end_s=max(r["end_s"] for r in qs),
        last_delivery_s=max(r["delivered_s"] for r in qs),
        worker_peak=peak([(q["start_s"], q["end_s"]) for q in qs], 6),
        broker_peak=peak(model_spans, 4),
        valid=sum(bool(r["valid"]) for r in report["slots"]),
        wall_s=wall,
        inventory_complete=True,
        generated=sum(v[0]["completion"] for v in done.values()),
        calls=len(done),
        batch_sha=digest(b / "batch.json"),
        requests_sha=digest(b / "requests.jsonl"),
        index_sha=meta["public"]["index_sha256"],
        answers_sha=meta["digests"]["answers.jsonl"],
        metrics_sha=digest(b / "metrics.json"),
    )
    c.need(
        report["valid"] == stats["valid"]
        and report["generated"] <= m.max_tokens
        and report["broker_peak"] == stats["models"][c.MODEL]["peak"],
        "totals",
    )
    report["cpu_complete"] = (
        report["valid"] == m.n
        and stats["clean"] is True
        and not report["problems"]
        and m.fault == "none"
    )


def inventory(m, out, report):
    """Retain observed files and partial rows independently of the clean path. Never infer usage from silence."""
    b = out / "batch"
    public = b / "public"
    traces = b / "traces"
    observed = {}
    sizes = []
    faults = []
    # Finite names even after a crash. Do not follow arbitrary file names in broken receipts.
    paths = [
        out / "child.json",
        out / "permits.jsonl",
        out / "parent.json",
        out / "manifest.json",
        public / "index.json",
    ]
    paths += [
        b / n
        for n in (
            "batch.json",
            "metrics.json",
            "questions.jsonl",
            "errors.jsonl",
            "requests.jsonl",
            "answers.jsonl",
        )
    ]
    paths += [traces / (q + ".json") for q in m.ids]
    paths += [
        public / f"{i:05d}.{suffix}"
        for i in range(1, m.max_calls + 1)
        for suffix in ("request", "json")
    ]
    for p in paths:
        if not p.is_file():
            continue
        try:
            data = raw(p)
            observed[str(p.relative_to(out))] = c.sha(data)
            sizes.append(len(data))
        except (OSError, c.Error) as e:
            faults.append(type(e).__name__)
    report.update(
        file_pins=observed,
        archive_bytes=sum(sizes),
        largest_file=max(sizes, default=0),
        archive_faults=faults,
    )

    def partial(name):
        if "batch/" + name not in observed:
            return []
        result = []
        for line in raw(b / name).splitlines():
            try:
                x = c.parse(line)
                c.need(type(x) is dict and x.get("qid") in m.ids, "unbound_line")
                result.append(x)
            except (TypeError, ValueError) as e:
                faults.append(type(e).__name__)
        return result

    ev = partial("requests.jsonl")
    qs = partial("questions.jsonl")
    for q, row in zip(m.ids, report["slots"], strict=True):
        rows = [a for a in ev if a["qid"] == q]
        questions = [x for x in qs if x["qid"] == q]
        sub = [a for a in rows if a.get("event") == "submit"]
        sent = [a for a in rows if a.get("event") == "dispatch"]
        fin = [a for a in rows if a.get("event") == "finish"]
        counts = [f for f in fin if c.integer(f.get("completion")) and c.integer(f.get("prompt"))]
        trace = observed.get("batch/traces/" + q + ".json")
        state = None
        if trace:
            try:
                x = load(traces / (q + ".json"))
                state = x.get("qid") == q and x.get("state_known", True) is True
            except (AttributeError, ValueError) as e:
                faults.append(type(e).__name__)
        row.update(
            submit_seen=len(sub),
            dispatch_seen=len(sent),
            finish_seen=len(fin),
            trace=trace,
            state_known=state,
            counted_finish_seen=len(counts),
            counted_generated=sum(f["completion"] for f in counts),
            status=(
                ("failed_observed" if questions[0].get("error") else "unverified_export")
                if len(questions) == 1
                else "partial" if sub else "unobserved"
            ),
        )
        if len(questions) == 1:
            row.update(attempts=questions[0].get("attempts"), error=questions[0].get("error"))
    # Journal grants are spent even if the worker never reports a transport result.
    # A dispatch log alone (before the parent checks the request) does not prove a grant.
    attempts = defaultdict(list)
    granted = set()
    returned = set()
    refused = set()
    for e in ev:
        if c.integer(e.get("index")):
            attempts[e["index"]].append(e)
    journal = out / "permits.jsonl"
    if journal.is_file():
        for record in raw(journal).splitlines():
            try:
                z = c.parse(record)
                f = z["frame"]
                idx = f["item"]["index"]
                c.need(c.integer(idx), "index")
                attempts.setdefault(idx, [])
                if z["accepted"] is not True:
                    refused.add(idx)
                elif f["op"] == "permit":
                    granted.add(idx)
                elif f["op"] == "complete":
                    returned.add(idx)
            except (ValueError, TypeError, KeyError) as exc:
                faults.append(type(exc).__name__)
    report["tickets"] = []
    for i, events in sorted(attempts.items()):
        finishes = [e for e in events if e.get("event") == "finish"]
        known = len(finishes) == 1 and all(
            c.integer(finishes[0].get(k)) for k in ("prompt", "completion")
        )
        seq = [e.get("event") for e in events]
        report["tickets"].append(
            dict(
                index=i,
                slot=m.ids.index(events[0]["qid"]) if events else None,
                events=seq,
                grant=i in granted,
                completed=i in returned,
                refused=i in refused,
                request_seen=f"batch/public/{i:05d}.request" in observed,
                value_seen=f"batch/public/{i:05d}.json" in observed,
                prompt=finishes[0]["prompt"] if known else None,
                completion=finishes[0]["completion"] if known else None,
                usage_unknown=i in granted and (not known or i not in returned),
            )
        )


def inspect(out, msha, psha):
    c.need(
        out.resolve() == out
        and out.parent == c.HERE / ".runs"
        and re.fullmatch("[0-9a-f]{32}", out.name),
        "scope",
    )
    c.need(
        digest(out / "manifest.json") == msha and digest(out / "parent.json") == psha,
        "external_pin",
    )
    m = c.Manifest.load(load(out / "manifest.json"))
    par = load(out / "parent.json")
    c.need(out.name == m.run == par["run"] and par["manifest_sha"] == msha, "cross_run")
    report = dict(
        scope="cpu_synthetic_only",
        run=m.run,
        manifest_sha=msha,
        parent_sha=psha,
        within_60s=False,
        service_measured=False,
        cpu_complete=False,
        inventory_complete=False,
        valid=0,
        wall_s=None,
        first=par["first"],
        problems=list(par["problems"]),
        slots=[
            dict(slot=i, status="unknown", attempts=None, known_usage=False, valid=False)
            for i in range(m.n)
        ],
    )
    try:
        inventory(m, out, report)
        c.need(not report["archive_faults"], "partial_archive")
        c.need(digest(out / "permits.jsonl") == par["journal_sha"], "journal_digest")
        grants, done = replay_journal(m, par, lines(out / "permits.jsonl"))
        for q, row in zip(m.ids, report["slots"], strict=True):
            keys = [k for k, (t, _) in grants.items() if t["qid"] == q]
            row.update(
                grants=len(keys),
                acknowledged=sum(k in done for k in keys),
                unknown_grants=sum(k not in done for k in keys),
            )
        c.need(
            par["rc"] == 0
            and m.origin_ns <= par["start_ns"] <= par["exit_ns"] < m.expires
            and not par["unknown_grants"]
            and not par["first"],
            "controller_failed",
        )
        ledger(m, out, report, grants, done)
    except Exception as exc:
        code = str(exc) if type(exc) is c.Error else type(exc).__name__
        report["first"] = report["first"] or code
        report["problems"].append(code)
        report["cpu_complete"] = False
        report["inventory_complete"] = False
    return report


def main():
    c.local_only()
    ap = argparse.ArgumentParser(allow_abbrev=False)
    for k in ("run", "manifest_sha", "parent_sha", "result_sha"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args()
    c.need(re.fullmatch("[0-9a-f]{32}", a.run), "run")
    out = c.HERE / ".runs" / a.run
    c.need(digest(out / "result.json") == a.result_sha, "result_digest")
    previous = load(out / "result.json")
    current = inspect(out, a.manifest_sha, a.parent_sha)
    timestamp = previous.pop("receipt_ns")
    m = c.Manifest.load(load(out / "manifest.json"))
    c.need(timestamp >= load(out / "parent.json")["exit_ns"], "receipt_clock")
    if timestamp >= m.expires:
        current["cpu_complete"] = False
        current["problems"].append("receipt_deadline")
    c.need(c.pin(previous) == c.pin(current), "receipt_changed")
    print(
        c.encode(
            dict(
                consistent=True,
                cpu_complete=current["cpu_complete"],
                valid=current["valid"],
                within_60s=False,
            )
        ).decode()
    )
    return 0 if current["cpu_complete"] else 2


if __name__ == "__main__":
    sys.exit(main())
