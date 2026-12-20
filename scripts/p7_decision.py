"""Offline P7 interpretation. A positive diagnostic never changes a production setting."""
from scripts.p5_blind import require
from scripts.p5_metrics import TARGETS


def needs_prose(arm, readings, target):
    """Both readers need at least one new sentence in every eligible sufficient group."""
    eligible = set(arm["supported"])
    copied = {i for i, row in enumerate(readings["sentences"], 1) if row["copied_text"]}
    for reader in arm["readers"]:
        choices = reader["groups"][TARGETS.index(target)] or []
        full = [g for g in choices if g and eligible.issuperset(g)]
        if not full or any(copied.issuperset(g) for g in full):
            return False
    return True


def observed(result):
    """Inspect the actual key-order trace before any deletion."""
    for key, order in (("A", ["text", "uses"]), ("B", ["uses", "text"])):
        records = [e for e in result["events"] if e["name"] == key + ".write"]
        require(len(records) == 1, "Writer attempt count mismatch")
        raw = result["arms"][key]["raw"]
        if not raw or records[0].get("field_order") != [order] * len(raw):
            return False
    return True


def _harm(stats, audit, name):
    totals = audit["totals"][name]
    arm = stats["arms"][name]
    return dict(empty=arm["empty"], misbound=arm["misbound_any"], overreach=arm["overreach_any"],
                missing_side=sum(totals.get(prefix + "_missing_side_any", 0) for prefix in ("local", "cross")))


def assess(stats, audit, paired, runs):
    cases = {row["question_sha256"]: row["arms"] for row in stats["items"]}
    require(set(cases) == set(runs) and len(cases) == 6, "Incomplete panel")
    valid = [q for q in cases if observed(runs[q])]
    pairs = {(r["left"], r["right"]): r["preference"] for r in stats["pairs"]}
    harm = {name: _harm(stats, audit, name) for name in ("R_post", "A_post", "B_post")}
    report = dict(order_verified=valid, harms=harm, arms={})
    for key, other in (("A_post", "B_post"), ("B_post", "A_post")):
        original = paired["pairs"][key + "_vs_R_post"]
        pref = pairs[(key, "R_post")]
        gains = []
        for q, arms in cases.items():
            ids = set(arms[key]["grounded"]) - set(arms["R_post"]["grounded"])
            for tid in sorted(ids):
                if needs_prose(arms[key], audit["items"][q][key], tid):
                    gains.append([q, tid])
        tests = dict(manipulation=len(valid) >= 5, protected=original["lost"] == 0,
                     gain_over_R=original["delta"] > 0,
                     gain_over_other=stats["arms"][key]["grounded"] > stats["arms"][other]["grounded"],
                     new_prose=bool(gains), preference=pref["wins"] > pref["losses"])
        for field, count in harm[key].items():
            tests[field] = count <= min(harm[other][field], harm["R_post"][field])
        report["arms"][key] = dict(criteria=tests, new_prose_gains=gains, replication_signal=all(tests.values()))
    return report
