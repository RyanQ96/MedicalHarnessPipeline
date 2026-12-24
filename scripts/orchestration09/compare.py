"""Reproducible equivalence check. All pressure here is deliberately synthetic, never timed as speedup."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inventory as inv
import argparse
from threading import Barrier, Event
import time
from broker import Ticket, Limits, raw, sha, need, NS, MODELS
from replay import replay


class Inline:
    """Reference without the scheduler or graph checks: call the same in-memory reply function inline."""

    def __init__(self):
        self.fingerprints = {}

    def call(self, slot, node, model, body):
        key = (slot, node)
        need(key not in self.fingerprints, "duplicate_reference")
        t = Ticket("reference", len(self.fingerprints) + 1, slot, node, model, sha(body), len(body))
        answer = raw(inv.answer(t, inv.json.loads(body), "none"))
        self.fingerprints[key] = [model, sha(body), sha(answer)]
        return answer


def reference(n):
    items = inv.inventory(n)
    h = inv.Inventory(inv.settings(1), items)
    inline = Inline()
    output = []
    with inv.connect(inline):
        for slot, (qid, text, _) in enumerate(items):
            token = inv.SLOT.set(slot)
            try:
                state = h.run(qid, text)
            finally:
                inv.SLOT.reset(token)
            need(not inv.export.verbatim_issues(state), "reference_evidence")
            row = inv.export.render(state, "inventory", "offline")
            output.append((slot, sha(raw(row)), inv.state_hash(state)))
    return dict(
        ordered_wire=sha(raw(sorted(inline.fingerprints.items()))),
        ordered_exports=sha(raw([(s, r) for s, r, _ in output])),
        ordered_state=sha(raw([(s, h) for s, _, h in output])),
    )


class Gates:
    """Deterministic schedule adversary. No sleeps. Rendezvous only, not service timing."""

    def __init__(self):
        self.cross = Barrier(2)
        self.same = Barrier(2)
        self.refill = Event()

    def __call__(self, t, until):
        left = min(10, (until - time.monotonic_ns()) / NS)
        if (t.slot, t.node) in ((0, "plan"), (1, "claim_check")):
            self.cross.wait(left)
        if (t.slot, t.node) in ((0, "read.0"), (0, "check.1")):
            self.same.wait(left)
        if (t.slot, t.node) == (2, "plan"):
            self.refill.set()
        if (t.slot, t.node) == (0, "contrast"):
            need(self.refill.wait(left), "refill_missing")


def paired(n):
    need(3 <= n <= 116, "paired_count")
    base = reference(n)
    limits = Limits(questions=2, reports=3, qwen=2, gpt=1, ready=1)
    b, rows = inv.run(n, limits, hook=Gates())
    stats = replay(b.log, b.graphs, limits, rows)
    need(stats["clean"] and all(base[k] == stats[k] for k in base), "serial_mismatch")
    need(stats["cross_question_models"] and stats["same_question_reports"], "missing_overlap")

    def position(op, s):
        return next(e["seq"] for e in b.log if e["kind"] == op and e["slot"] == s)

    need(position("export", 1) < position("start", 2) < position("export", 0), "lost_reordering")
    return (
        dict(
            offline=True,
            service_measured=False,
            sla=None,
            reference=base,
            parallel=stats,
            ordered_join=True,
            rolling_refill=True,
            matched=True,
        ),
        b.log,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--n", type=int, default=6)
    ap.add_argument("--journal", action="store_true")
    a = ap.parse_args()
    result, journal = paired(a.n)
    if a.journal:
        result["journal"] = journal
    print(raw(result).decode())
