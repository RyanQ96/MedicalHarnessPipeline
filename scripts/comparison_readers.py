"""Separate, terminal masked review with new readers and no prior ballot input."""
from argparse import ArgumentParser
import os
from unittest.mock import patch

from scripts import paired_delivery_readers as paired, paired_delivery_metrics as metrics
from scripts.p5_blind import load, qhash, require, signature

SOURCE = paired.SOURCE
ROOT = paired.baseline.HERE.parent / "wt-writer-comparison-97478af1"
DATA = ROOT / "data/comparison_delivery"
BASE = SOURCE / "comparison_review"
ARMS = ("original", "B0", "B2")
UP = "6fb7038ba9013312fa1f0189dc07021a0dfbe3405d2277784f1684be29169a03"
FIRST = "723021a5f388ecfe2837050ec8d179ce5c8008707a89d22183e74b54e2a145a9"
PRIOR = "f936eb4a163c442208ef8dabfd1e1931624efe00787d96f01c65a358dffeaf70"
CODE = "a347cebce0f465ef384846dc4700351f96f4f3b36a1797eaf163e54c4e8f8bc9"
PLAN = "3e05ed08d6e8ff589ed4b28e6a353b837619e80c0cacbedfad5c2ed710f76e52"
REVIEW = "9cc43a4275ea1d17dee45390c5ef42f489f7d7a4bf0ca61e7d39181a0c5a20ac"


def guard_inputs(old, current, ledger, position):
    """Join continuations to the exact controls and count new work separately."""
    require(current["original"] == old["original"] and current["bindings"] == old["bindings"]
            and set(current["candidates"]) == {"B0", "B2"}
            and current["candidates"]["B0"] == old["candidates"]["B0"], "Control changed")
    first = old["candidates"]["B0"]
    repair = current["candidates"]["B2"]
    events, event = repair["events"], repair["outcome"]
    draft, revised = event["first_draft"], event["candidate"]
    require(draft and draft == first["outcome"]["candidate"], "Different first draft")
    require(not revised or [v["spans"] for v in draft] == [v["spans"] for v in revised],
            "Changed position or source bindings")
    require(event["attempts"] == len(events) and 2 <= len(events) <= 4 and
            events[0] == dict(first["events"][0], replayed=True), "Unverified replay")
    names = ["write", "complete", "local", "whole"][:len(events)]
    require([e["stage"] for e in events] == ["full_writer_" + tag for tag in names], "Event sequence")
    keys = [f"{position}.B2.{tag}" for tag in names[1:]]
    require(set(keys) == {k for k in ledger if k.startswith(f"{position}.")} and
            all(row["request_sha256"] == ledger[k]["request"] and not row.get("replayed")
                for row, k in zip(events[1:], keys, strict=True)), "Physical call mismatch")
    # The ordinary admission validator accepts three billed calls at most.
    # Supply only new calls to that validator, preserving the first draft in the audit.
    return dict(current, candidates=dict(B0=first, B2=dict(repair, events=events[1:],
                          outcome=dict(event, attempts=len(events) - 1))))


def extract(trace, before, after, cfg, ledger, position):
    data = guard_inputs(before, after, ledger, position)
    with patch.object(paired, "ARMS", ARMS):
        item, audit = paired.extract(trace, before["original"], data, cfg)
    repair = after["candidates"]["B2"]["outcome"]
    audit["B2"].update(physical_attempts=audit["B2"]["attempts"], attempts=repair["attempts"],
                       replayed=1, first_hash=signature(repair["first_draft"]),
                       unchanged_draft=repair["candidate"] == repair["first_draft"])
    return item, audit


def verify_inventory(base, filename, sha):
    inventory = paired.checked(base, filename, sha)
    for row in inventory.read_text().splitlines():
        digest, name = row.split()
        paired.checked(base, name, digest)


def records(results):
    checked = paired.checked
    verify_inventory(ROOT, "docs/results/writer_delivery/comparison.sha256", CODE)
    # Only the original states, deliveries and physical ledgers are re-used.
    controls, _ = paired.records(UP, FIRST, PRIOR)
    prior = load(checked(paired.DELIVERY, "results.lock", PRIOR))
    plan = load(checked(DATA, "plan.json", PLAN))
    done = load(checked(DATA, "results.lock", results))
    for file, sha in done["files"].items():
        checked(DATA, file, sha)
    require(plan["original"] == UP and plan["prior"] == PRIOR and plan["code"] == CODE and
            plan["prior_plan"] == FIRST and done["files"]["plan.json"] == PLAN and
            done["reserved"] <= 49152 and len(done["calls"]) <= 18, "Unmatched experiment")
    entry = [f"{i}.B2.complete" for i in range(1, 7)]
    require(plan["requests"] == {k:done["calls"][k]["request"] for k in entry} and
            entry == done["order"][:6] and sorted(done["order"]) == sorted(done["calls"]),
            "Unexpected calls")
    run = SOURCE / "original/run"
    cfg = load(run / "manifest.json")["config"]
    items, details = [], {}
    for i, control in enumerate(controls, 1):
        fn = f"outputs/{i}.json"
        before = load(checked(paired.DELIVERY, fn, prior["files"][fn]))
        after = load(checked(DATA, fn, done["files"][fn]))
        qid = before["original"]["metadata"]["info_need_id"]
        trace = load(run / "traces" / (qid + ".json"))
        item, detail = extract(trace, before, after, cfg, done["calls"], i)
        require(plan["answers"][i-1] == signature(before["original"]) and
                item["question"] == control["question"] and all(
                    item["arms"][k] == control["arms"][k] for k in ("original", "B0")),
                "Changed original or B0")
        items.append(item)
        details[qhash(item["question"])] = detail
    return items, details


def stage(step, items, audit, signed, base=BASE, check=False, **kwargs):
    from scripts import comparison_gate
    # Reuse the exact reader contract in a private process with the new third label.
    # Witness identity is used exclusively by the terminal post-unmask screen.
    def evaluate(stats, details):
        return comparison_gate.assess(stats, details, qhash(items[0]["question"]))
    with patch.object(paired, "ARMS", ARMS), patch.object(metrics, "assess", evaluate):
        paired.stage(step, items, audit, signed, base, check=check, **kwargs)


def main():
    os.umask(0o077)
    p = ArgumentParser(description=__doc__)
    p.add_argument("step", choices=("phase1","phase2","score"))
    p.add_argument("--results", required=True)
    p.add_argument("--review", required=True)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    verify_inventory(paired.baseline.HERE, "docs/results/full_writer/review.sha256", REVIEW)
    verify_inventory(paired.baseline.HERE, "docs/results/full_writer/comparison.sha256", args.review)
    items, audit = records(args.results)
    signed = dict(up=UP, prior=PRIOR, code=CODE, plan=PLAN, results=args.results, review=args.review)
    stage(args.step, items, audit, signed, check=args.check)
    print("Verified", args.step, paired.baseline.digest(BASE / "commitments.json"))


if __name__ == "__main__":
    main()
