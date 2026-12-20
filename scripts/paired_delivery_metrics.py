"""Offline delivery screen on one sealed P5 batch and its delivered sentence audits."""

from collections import Counter

from scripts.p5_metrics import OUTCOMES, TARGETS
from scripts.p7_decision import needs_prose


ARMS = ("B0", "B1", "original")
PAIRS = (("B0", "original"), ("B1", "original"), ("B1", "B0"))
HARMS = ("empty", "misbound", "overreach", "missing_side")


def _validate(stats, details):
    items = stats["items"]
    questions = {item["question_sha256"] for item in items}
    if len(items) != 6 or len(questions) != 6 or questions != set(details):
        raise ValueError("Require the same six distinct questions in ballots and audits")
    for item in items:
        audits = details[item["question_sha256"]]
        if set(item["arms"]) != set(ARMS) or set(audits) != set(ARMS):
            raise ValueError("Require B0, B1 and original for every question")
        for key, audit in audits.items():
            rows = audit["sentences"]
            if len(rows) != item["arms"][key]["stats"]["sentences"]:
                raise ValueError("Sentence count differs between ballots and audit")
            if type(audit["fallback"]) is not bool or not isinstance(audit["export_sha256"], str):
                raise ValueError("Require fallback flag and export digest")
            for row in rows:
                if (not isinstance(row["text"], str)
                        or any(type(row[k]) is not bool for k in ("missing_side_any", "relation_error_any"))
                        or any(type(row[k]) is not int or row[k] < 0
                               for k in ("irrelevant_any", "n_reports", "n_links"))
                        or row["irrelevant_any"] > row["n_links"]):
                    raise ValueError("Invalid sentence audit")


def _arm(stats, details, key):
    totals = stats["arms"][key]
    rows = [s for q in details.values() for s in q[key]["sentences"]]
    fallback = sorted(q for q, audits in details.items() if audits[key]["fallback"])
    relations = Counter()
    for item in stats["items"]:
        a, b = item["arms"][key]["readers"]
        relations[a["relation"] if a["relation"] == b["relation"] else "split"] += 1
    return dict(
        grounded=totals["grounded"], sentences=len(rows), supported=totals["supported"],
        unsupported=totals["unsupported"], support_disagreement=totals["support_disagreement"],
        empty=totals["empty"], misbound=totals["misbound_any"], overreach=totals["overreach_any"],
        missing_side=sum(s["missing_side_any"] for s in rows),
        relation_error=sum(s["relation_error_any"] for s in rows),
        relation_consensus=dict(relations), cross_report=sum(s["n_reports"] > 1 for s in rows),
        links=sum(s["n_links"] for s in rows), irrelevant_links=sum(s["irrelevant_any"] for s in rows),
        fallback=len(fallback), fallback_ids=fallback,
    )


def _outcomes(item, key, other):
    # P5 records B0 vs B1. Orient both joint and individual votes toward B1.
    left, right = sorted((key, other))
    pair, = (p for p in item["pairs"] if (p["left"], p["right"]) == (left, right))
    reverse = {"wins": "losses", "losses": "wins"} if key != left else {}
    joint = pair["preference"]
    return reverse.get(joint, joint), [reverse.get(v, v) for v in pair["reader_preferences"]]


def _case(item, audits, key, other):
    candidate, baseline = (item["arms"][k] for k in (key, other))
    a, b = audits[key], audits[other]
    current, prior = (set(arm["grounded"]) for arm in (candidate, baseline))
    gained = sorted(current - prior)
    texts, originals = ([s["text"] for s in audit["sentences"]] for audit in (a, b))
    copied = set(originals)
    readings = {"sentences": [{"copied_text": text in copied} for text in texts]}
    pref, readers = _outcomes(item, key, other)
    return dict(
        gained=gained, lost=sorted(prior - current), retained=sorted(prior & current),
        new_prose_gains=[tid for tid in gained
                         if not a["fallback"] and needs_prose(candidate, readings, tid)],
        export_changed=a["export_sha256"] != b["export_sha256"], prose_changed=texts != originals,
        fallback=a["fallback"], comparator_fallback=b["fallback"],
        preference=pref, reader_preferences=readers,
    )


def _tally(votes):
    counts = Counter(votes)
    return {outcome: counts[outcome] for outcome in OUTCOMES}


def _compare(stats, details, arms, key, other):
    cases = {item["question_sha256"]: _case(item, details[item["question_sha256"]], key, other)
             for item in stats["items"]}

    def ids(field):
        return [[q, tid] for q, case in cases.items() for tid in case[field]]

    pref = _tally(c["preference"] for c in cases.values())
    fallback_wins = sum(c["fallback"] and c["preference"] == "wins" for c in cases.values())
    # Keep all six deliveries, including losses. Only a candidate win can earn credit.
    qualifying = dict(pref, wins=pref["wins"] - fallback_wins, fallback_wins=fallback_wins)
    result = dict(
        candidate=key, comparator=other, items=cases, preference=pref,
        qualifying_preference=qualifying,
        reader_preferences=[_tally(c["reader_preferences"][i] for c in cases.values()) for i in range(2)],
        export_changed=sum(c["export_changed"] for c in cases.values()),
        prose_changed=sum(c["prose_changed"] for c in cases.values()),
        new_prose_gains=ids("new_prose_gains"),
    )
    for field in ("gained", "lost", "retained"):
        changes = ids(field)
        result[field] = len(changes)
        result[field + "_ids"] = changes
    result["delta"] = result["gained"] - result["lost"]
    result["qualifying_gained_ids"] = [pair for pair in result["gained_ids"] if not cases[pair[0]]["fallback"]]
    result["qualifying_gained"] = len(result["qualifying_gained_ids"])
    if other == "original":
        criteria = dict(protected=result["lost"] == 0, new_prose=bool(result["new_prose_gains"]),
                        preference=qualifying["wins"] > qualifying["losses"])
        for field in HARMS:
            criteria[field] = arms[key][field] <= arms[other][field]
        result.update(criteria=criteria, replication_signal=all(criteria.values()))
    return result


def assess(stats, details):
    """Compare delivered outputs from p5_metrics.evaluate and matching ordered audits.

    Target ids are [question_sha256, tN]. Delivered gains and joint preferences
    include fallbacks. Qualifying gains, new-prose gains and qualifying wins
    exclude candidate fallback credit. Only comparisons to original are gated.
    """
    _validate(stats, details)
    arms = {key: _arm(stats, details, key) for key in ARMS}
    pairs = {f"{key}_vs_{other}": _compare(stats, details, arms, key, other) for key, other in PAIRS}
    return dict(questions=6, targets=6 * len(TARGETS), arms=arms, pairs=pairs)
