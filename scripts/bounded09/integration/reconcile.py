"""Reconcile actual public hashes, original metrics and non-private usage; no recovery from HTTP payloads."""

from boundary import c, policy09 as p


def rows(path, n, limit):
    with path.open("rb") as f:
        for _ in range(n):
            b = f.readline(limit + 1)
            if not b:
                return
            c.need(len(b) <= limit and b.endswith(b"\n"), "record_budget")
            yield c.parse(b)
        c.need(not f.read(1), "extra_row")


def partial(batch, book):
    # Finish rows may survive a parent/child pipe interruption or a missing public value.
    usage = {k: v[:2] for k, v in book.auth.finished.items()}
    usage.update({k: v[:2] for k, v in getattr(book, "partial", {}).items()})
    opened = set(book.auth.grants)
    complete = False
    conflict = False
    try:
        for row in rows(batch / "requests.jsonl", 3 * book.m.max_calls, 65536):
            k = f"{row['batch']}-{row['index']}"
            if row["event"] == "dispatch":
                opened.add(k)
            if row["event"] == "finish" and all(
                c.integer(row.get(f)) for f in ("prompt", "completion")
            ):
                actual = (row["prompt"], row["completion"])
                if k in usage and usage[k] != actual:
                    conflict = True
                elif k in opened:
                    usage[k] = actual
        complete = True
    except Exception:
        pass
    unknown = sorted(opened - set(usage))
    known = sum(v[1] for v in usage.values())
    return dict(
        ledger_readable=complete,
        unknown=unknown,
        disputed=conflict,
        known_generated=known,
        generated=known if complete and not conflict and not unknown else None,
    )


def accept(r, book):
    m = r.m
    batch = r.batch
    lim = r.resource.plan.limits

    def load(name, size):
        return c.parse(p.bounded(batch / name, size, True)[2])

    meta = load("batch.json", lim.control)
    metrics = load("metrics.json", lim.control)
    c.need(
        book.end
        and not book.first
        and metrics == r.metrics.replay(batch)
        and metrics["clean"]
        and metrics["mode"] == meta["mode"] == "local_pair"
        and metrics["valid"] == m.n == metrics["questions"]
        and metrics["includes_service_start"]
        and meta["external_start"]
        and meta["admission"] == "qwen"
        and tuple(meta["ids"]) == m.ids
        and meta["config_sha256"] == r.f.sha(r.f.encode(r.cfg))
        and meta["input_sha256"] == r.f.sha(r.f.encode(r.pairs))
        and meta["public"]["complete"],
        "batch_replay",
    )
    caps = dict(r.limits, budget=7)
    caps[r.dispatch.GPT] = 0
    c.need(
        meta["limits"] == caps
        and 0 < metrics["batch_wall_s"] == meta["batch_wall_s"] < m.deadline_s,
        "clock_or_caps",
    )
    index = load("public/index.json", lim.index)
    c.need(
        p.bounded(batch / "public/index.json", lim.index)[1] == meta["public"]["index_sha256"]
        and index == r.metrics._public_index(batch, meta)
        and all(z["state_known"] for z in index["traces"]),
        "index",
    )
    tickets = index["tickets"]
    seen = set()
    for t in tickets:
        k = t["ticket"]
        item = book.auth.grants[k]
        used = book.auth.finished[k]
        c.need(
            k not in seen
            and t["replayable"]
            and t["qid"] == item["qid"]
            and t["ordinal"] == item["ordinal"]
            and t["tag"] == "fast_" + item["stage"]
            and t["request_sha256"] == item["request"]
            and t["value_sha256"] == used[2],
            "ticket",
        )
        seen.add(k)
    c.need(seen == set(book.auth.finished) == set(book.auth.grants), "wire_total")
    done = set()
    for e in rows(batch / "requests.jsonl", 3 * m.max_calls, lim.ticket_line):
        if e["event"] != "finish":
            continue
        k = f"{e['batch']}-{e['index']}"
        c.need(
            k not in done
            and (e["prompt"], e["completion"]) == book.auth.finished[k][:2]
            and e["response_sha256"] == book.ids[k]
            and e["status"] == 200
            and e["finish"] == "stop"
            and not e["error"]
            and not e.get("incomplete"),
            "usage_binding",
        )
        done.add(k)
    c.need(done == seen, "missing_finish")
    qs = rows(batch / "questions.jsonl", m.n, lim.question_line)
    answers = rows(batch / "answers.jsonl", m.n, lim.answer_line)
    for (qid, text), q, a in zip(r.pairs, qs, answers, strict=True):
        c.need(
            qid == q["qid"] == a["metadata"]["info_need_id"]
            and text == a["metadata"]["info_need"]
            and q["fast_status"] == "delivered"
            and not q.get("incomplete")
            and not q["error"]
            and a["sentences"]
            and a["references"]
            and a["response_str"].strip()
            and 0
            <= q["submitted_s"]
            <= q["start_s"]
            <= q["end_s"]
            <= q["delivered_s"]
            <= metrics["batch_wall_s"],
            "invalid_export",
        )
    return dict(
        n=m.n,
        wall_s=metrics["batch_wall_s"],
        limit_s=60 * m.n,
        ledger=meta["digests"],
        public=meta["public"]["index_sha256"],
    )
