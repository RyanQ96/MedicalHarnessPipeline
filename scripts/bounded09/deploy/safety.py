"""Evidence shape for a controlled handoff. Synthetic receipts cannot authorize live work."""

import threading
import time
import policy as p
from policy import c


class Gate:
    """Serialize each simulated POST gate; a denial closes all lanes before unwinding."""

    def __init__(self, m, intent, x):
        c.need(x["live"] is False and m == p.manifest(x, m.origin_ns), "fixture_gate")
        self.m = m
        self.intent = intent
        self.fault = x["fault"]
        self.first = None
        self.used = set()
        self.stopped = threading.Event()
        self.lock = threading.RLock()

    def stop(self, code):
        self.stopped.set()
        with self.lock:
            self.first = self.first or code

    def once(self, f, at):
        with self.lock:
            c.need(not self.stopped.is_set(), "latched")
            try:
                k = f["item"]["key"]
                c.need(at <= time.monotonic_ns() < self.m.expires, "deadline")
                c.need(f["scope"] == self.intent and k not in self.used, "repeat_prepost")
                if self.fault == "guard":
                    raise PermissionError("synthetic refusal")
                c.need(not self.stopped.is_set(), "latched")
                self.used.add(k)
                return prepost(self.intent, f, at)
            except BaseException as exc:
                self.stop("guard_denied" if isinstance(exc, PermissionError) else "prepost_failed")
                raise c.Error(self.first) from None


def prepost(intent, f, at):
    return dict(
        kind="simulated_not_hardware",
        scope=intent,
        post=c.pin(f),
        at_ns=at,
        required_guard=p.REQUIRED_SOURCE["09b_interlock"],
        real_monitor=None,
        real_cards=None,
    )


ORDER = ("drain", "mandatory_close", "idle", "release")


def lifecycle(parent, fault):
    # Departure and inspection are distinct roles. These are *only* toy fault vectors.
    scope = parent["intent"]
    owner = c.pin([scope, "toy_owner"])
    audit = c.pin([scope, "toy_audit"])
    steps = []
    for stage in ORDER:
        ok = stage != fault
        if stage == "drain":
            data = dict(
                owned_leader=owner,
                requested="TERM",
                outstanding=0,
                rc=0 if ok else -9,
                eof=ok,
                observed_children=0 if ok else None,
            )
        elif stage == "mandatory_close":
            data = dict(original_close="fixture" if ok else None)
        elif stage == "idle":
            data = dict(first_only=True, cards=[ok, True])
        else:
            data = dict(
                observer=audit, owner=owner, cards=[True, ok], locks=[ok, ok], ports=[ok] * 4
            )
        steps.append(dict(stage=stage, data=data))
    return dict(
        kind="synthetic_only",
        intent=scope,
        child_rc=parent["rc"],
        hardware=None,
        monitor=None,
        live_release=None,
        owner=owner,
        steps=steps,
    )


def assess(life, parent):
    c.need(
        life["kind"] == "synthetic_only"
        and life["intent"] == parent["intent"]
        and life["child_rc"] == parent["rc"]
        and all(life[k] is None for k in ("hardware", "monitor", "live_release")),
        "lifecycle_scope",
    )
    c.need(tuple(s["stage"] for s in life["steps"]) == ORDER, "cleanup_order")
    a, b, d, e = [s["data"] for s in life["steps"]]
    owner = life["owner"]
    c.need(
        owner == c.pin([parent["intent"], "toy_owner"])
        and a["owned_leader"] == e["owner"] == owner
        and e["observer"] == c.pin([parent["intent"], "toy_audit"]) != owner,
        "ownership",
    )

    def zero(v):
        return type(v) is int and v == 0

    checks = [
        a["requested"] == "TERM"
        and zero(a["outstanding"])
        and zero(a["rc"])
        and a["eof"] is True
        and zero(a["observed_children"]),
        b["original_close"] == "fixture",
        d["first_only"] is True and c.pin(d["cards"]) == c.pin([True, True]),
        all(
            c.pin(e[k]) == c.pin([True] * n) for k, n in [("cards", 2), ("locks", 2), ("ports", 4)]
        ),
    ]
    return [phase for phase, ok in zip(ORDER, checks, strict=True) if not ok]
