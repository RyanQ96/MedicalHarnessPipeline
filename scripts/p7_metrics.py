"""Paired P7 diagnostics on unmasked, validated ballots and frozen admission records."""

from collections import Counter

from scripts.p5_metrics import TARGETS, evaluate


PAIRS = (("B_post", "A_post"), ("A_post", "R_post"), ("B_post", "R_post"))
CAUSES = ("deleted_required", "support_drift", "group_drift")


def _pair(current, original):
    after, before = set(current["grounded"]), set(original["grounded"])
    return dict(gained=sorted(after - before), lost=sorted(before - after),
                retained=sorted(before & after), delta=len(after) - len(before))


def _admission(raw, post, run):
    """Locate a lost target's first break in the original sufficient groups.

    Deletion means at least one reader lost every originally dual-full group.
    Drift is compatible with changed context or different judgments. These are
    observations on the ballots, not causal estimates of what was recoverable.
    """
    rows, kept = run["raw"], run["final_indices"]
    if (len(rows) != raw["stats"]["sentences"] or len(kept) != post["stats"]["sentences"]
            or any(type(i) is not int or not 1 <= i <= len(rows) for i in kept)
            or kept != sorted(set(kept)) or [rows[i - 1] for i in kept] != run["post"]):
        raise ValueError("Admission must be an exact ordered subset at original indices")

    original = set(raw["supported"])
    available = original.intersection(kept)
    confirmed = available.intersection(kept[i - 1] for i in post["supported"])
    change = _pair(post, raw)
    breaks = {}
    for target in change["lost"]:
        groups = [reader["groups"][TARGETS.index(target)] for reader in raw["readers"]]
        surviving = [any(available.issuperset(g) for g in choices) for choices in groups]
        still_full = [any(confirmed.issuperset(g) for g in choices) for choices in groups]
        reason = ("deleted_required" if not all(surviving) else
                  "support_drift" if not all(still_full) else "group_drift")
        breaks[target] = dict(reason=reason, surviving=surviving, still_full=still_full)
    return dict(**change, breaks=breaks, final_indices=kept,
                full_deleted=sorted(original - available), full_surviving=sorted(available),
                full_to_not_full=sorted(available - confirmed))


def _totals(rows, admission=False):
    counts = {key: sum(len(row[key]) for row in rows) for key in ("gained", "lost", "retained")}
    counts.update(delta=counts["gained"] - counts["lost"], at_risk=counts["lost"] + counts["retained"])
    if admission:
        reasons = Counter(v["reason"] for row in rows for v in row["breaks"].values())
        counts["breaks"] = {reason: reasons[reason] for reason in CAUSES}
        for name in ("full_deleted", "full_surviving", "full_to_not_full"):
            counts[name] = sum(len(row[name]) for row in rows)
    return counts


def contrasts(decoded, runs):
    """Compare post arms within question and track raw-to-post loss by original index.

    decoded is the input to p5_metrics.evaluate. runs maps question hashes to
    R/A/B admission records. Reader groups may differ, but every sentence of a
    sufficient group must be fully supported according to both readers.
    """
    scored = evaluate(decoded)["items"]
    if not scored or set(runs) != {row["question_sha256"] for row in scored}:
        raise ValueError("Expected matching nonempty question sets")
    items = []
    for row in scored:
        q, arms = row["question_sha256"], row["arms"]
        if set(arms) != {v for p in PAIRS for v in p} | set("RAB") or set(runs[q]) != set("RAB"):
            raise ValueError("Incomplete or unexpected arm set")
        pairs = {a + "_vs_" + b: _pair(arms[a], arms[b]) for a, b in PAIRS}
        changes = {a: _admission(arms[a], arms[a + "_post"], runs[q][a]) for a in "RAB"}
        items.append(dict(question_sha256=q, pairs=pairs, admission=changes))
    return dict(questions=len(items), targets=len(items) * len(TARGETS), items=items,
                pairs={p: _totals([x["pairs"][p] for x in items]) for p in items[0]["pairs"]},
                admission={a: _totals([x["admission"][a] for x in items], True) for a in "RAB"})
