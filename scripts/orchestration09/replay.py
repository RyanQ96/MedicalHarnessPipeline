"""Independent finite journal replay. No runtime callbacks, model or retained source text."""

from collections import Counter, defaultdict, deque
import re
from broker import Q, G, MODELS, need, raw, sha, NS


def digest(x):
    return isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x)


def replay(events, graphs, limits, rows=None):
    n = len(graphs)
    first = None
    prior = -1
    serial = 0
    need(
        1 <= n <= 116
        and len(events) >= 2
        and events[0]["kind"] == "batch"
        and events[-1]["kind"] == "sealed",
        "extent",
    )
    need(len(events) <= 4 * sum(map(len, graphs)) + 2 * n + 3, "event_budget")
    head = events[0]
    batch = head["batch"]
    need(
        re.fullmatch("[0-9a-f]{32}", batch)
        and head["n"] == n
        and head["graph"] == sha(raw(graphs))
        and head["limits"] == vars(limits),
        "binding",
    )
    meta = {}
    state = {}
    started = set()
    live = set()
    outputs = {}
    completed = [set() for _ in range(n)]
    seen = set()
    parked = {m: defaultdict(deque) for m in MODELS}
    ready = {m: deque() for m in MODELS}
    turn = {m: 0 for m in MODELS}
    active = {}
    peak = Counter()
    ready_peak = Counter()
    capacity = {Q: limits.qwen, G: limits.gpt}
    high_water = park_peak = 0
    cross = []
    same = []
    usage = Counter()
    traffic = Counter()
    tickets = {}
    reserved = 0
    for i, e in enumerate(events):
        op = e["kind"]
        ts = e["at_ns"]
        key = e["ticket"]
        need(i == e["seq"] and type(ts) is int and prior <= ts, "monotonic")
        prior = ts
        if op == "batch":
            need(i == 0, "duplicate_batch")
            continue
        if op == "sealed":
            need(
                i == len(events) - 1
                and not active
                and e["exports"] == sorted(outputs)
                and e["first"] == first,
                "closure",
            )
            need(
                e["unknown"] == sorted(k for k, v in state.items() if v == "unknown"),
                "unknown_inventory",
            )
            need(
                all(v in ("finish", "late", "unknown", "cancel") for v in state.values()),
                "open_ticket",
            )
            break
        if op == "stop":
            need(not first and e["reason"], "first_failure")
            first = e["reason"]
            continue
        if first:
            need(op in ("cancel", "unknown", "late"), "admission_after_stop")
        else:
            need(op not in ("cancel", "unknown", "late"), "unlatched_failure")
        if op in ("start", "export"):
            s = e["slot"]
            need(0 <= s < n, "slot")
            if op == "start":
                need(s not in started and len(live) < limits.questions, "question_window")
                started.add(s)
                live.add(s)
                high_water = max(high_water, len(live))
            else:
                need(
                    s in live and completed[s] == set(graphs[s]) and digest(e["signature"]),
                    "export_barrier",
                )
                outputs[s] = e["signature"]
                live.remove(s)
            continue
        if op == "park":
            s, node, m = e["slot"], e["node"], e["model"]
            serial += 1
            need(
                s in live
                and key == f"{batch}-{serial}"
                and key not in state
                and (s, node) not in seen,
                "ticket_identity",
            )
            route, deps = graphs[s][node]
            need(
                route == m and tuple(e["needs"]) == deps and set(deps) <= completed[s], "causality"
            )
            need(digest(e["request"]) and 0 < e["size"] <= limits.request_bytes, "request")
            seen.add((s, node))
            meta[key] = (s, node, m)
            state[key] = op
            parked[m][s].append(key)
            traffic[m] += e["size"]
            tickets[s, node] = [m, e["request"], None]
            reserved += 1
            need(reserved <= limits.callers, "producer_bounds")
            park_peak = max(park_peak, sum(len(q) for dq in parked.values() for q in dq.values()))
            continue
        need(key in state, "foreign_ticket")
        s, node, m = meta[key]
        old = state[key]
        if op == "ready":
            # Independently find the next non-empty slot cyclically; FIFO within it.
            choices = [j for j, q in parked[m].items() if q]
            need(
                old == "park"
                and s == min(choices, key=lambda j: (j - turn[m]) % n)
                and parked[m][s].popleft() == key,
                "unfair_grant",
            )
            turn[m] = (s + 1) % n
            ready[m].append(key)
            ready_peak[m] = max(ready_peak[m], len(ready[m]))
            need(len(ready[m]) <= limits.ready, "backpressure")
        elif op == "dispatch":
            need(
                old == "ready" and ready[m].popleft() == key and ts < limits.timeout * NS,
                "dispatch_order",
            )
            for k in active:
                other, name, model = meta[k]
                if other != s and m != model and not cross:
                    cross = [k, key]
                if (
                    other == s
                    and {node.split(".")[0], name.split(".")[0]} == {"read", "check"}
                    and node.split(".")[-1] != name.split(".")[-1]
                    and not same
                ):
                    same = [k, key]
            active[key] = ts
            peak[m] = max(peak[m], sum(meta[k][2] == m for k in active))
            need(peak[m] <= capacity[m], "capacity")
        elif op == "cancel":
            need(old in ("ready", "park"), "cancel_dispatched")
            reserved -= 1
        else:
            need(
                op in ("finish", "late", "unknown") and old == "dispatch" and key in active,
                "terminal",
            )
            active.pop(key)
            reserved -= 1
            if op != "unknown":
                need(digest(e["response"]) and 0 < e["size"] <= limits.response_bytes, "receipt")
                tickets[s, node][2] = e["response"]
            if op == "finish":
                completed[s].add(node)
                usage[m] += 1
        state[key] = op
    need(not reserved, "unreconciled")
    states = {e["slot"]: e["state_hash"] for e in events if e["kind"] == "export"}
    if not first:
        need(len(outputs) == n and not live and prior < limits.timeout * NS, "missing_export")
        if rows is not None:
            need(
                len(rows) == n
                and all(
                    r["slot"] == i
                    and r["signature"] == outputs[i]
                    and digest(r["state_hash"])
                    and r["state_hash"] == states[i]
                    for i, r in enumerate(rows)
                ),
                "output_order",
            )
    return dict(
        clean=not first,
        first=first,
        terminal=dict(Counter(state.values())),
        exported=len(outputs),
        ordered_state=sha(raw(sorted(states.items()))),
        slots_unexported=sorted(set(range(n)) - set(outputs)),
        requests=serial,
        completed=dict(usage),
        bytes_requested=dict(traffic),
        window=high_water,
        ready_peak=dict(ready_peak),
        park_peak=park_peak,
        active_peak=dict(peak),
        cross_question_models=cross,
        same_question_reports=same,
        ordered_wire=sha(raw(sorted(tickets.items()))),
        ordered_exports=sha(raw(sorted(outputs.items()))),
        journal=sha(raw(events)),
    )
