"""Second Writer repair screen on a single complete blinded panel."""

from scripts import paired_delivery_metrics as delivery
from scripts.p5_metrics import TARGETS


ARMS = ("B0", "B2", "original")
PAIRS = (("B0", "original"), ("B2", "original"), ("B2", "B0"))
WITNESS_TARGETS = ("t1", "t2")


def _validate(stats, details):
    # Only the frozen validator expects the first repair label. Adapt its view
    # without changing module constants, ballots or the labels used for scoring.
    writer, = set(delivery.ARMS) - {"B0", "original"}

    def view(arms):
        if set(arms) != set(ARMS):
            raise ValueError("Require B0, B2 and original for every question")
        return {"B0": arms["B0"], writer: arms["B2"], "original": arms["original"]}

    items = [dict(question_sha256=item["question_sha256"], arms=view(item["arms"]))
             for item in stats["items"]]
    delivery._validate({"items": items}, {q: view(audit) for q, audit in details.items()})


def assess(stats, details, witness_hash):
    """Apply the original delivery screens and the prespecified B2 repair checks.

    The signal summarizes the numerical screen. Inspect the actual comparison
    and its citations before concluding that the missing conditions were restored.
    """
    _validate(stats, details)
    if witness_hash not in details:
        raise ValueError("Registered comparison witness missing from panel")
    arms = {key: delivery._arm(stats, details, key) for key in ARMS}
    pairs = {f"{key}_vs_{other}": delivery._compare(stats, details, arms, key, other)
             for key, other in PAIRS}

    direct = pairs["B2_vs_B0"]
    pref = direct["qualifying_preference"]
    case = direct["items"][witness_hash]
    grounded = sorted(case["gained"] + case["retained"])
    criteria = dict(
        original_screen=pairs["B2_vs_original"]["replication_signal"],
        witness_grounded=set(WITNESS_TARGETS).issubset(grounded),
        witness_no_fallback=not case["fallback"],
        protected=direct["lost"] == 0,
        gain_over_B0=arms["B2"]["grounded"] > arms["B0"]["grounded"],
        preference=pref["wins"] >= pref["losses"],
    )
    for field in delivery.HARMS:
        criteria[field] = arms["B2"][field] <= arms["B0"][field]
    repair = dict(
        criteria=criteria, replication_signal=all(criteria.values()),
        witness=dict(question_sha256=witness_hash, required=list(WITNESS_TARGETS),
                     grounded=grounded, fallback=case["fallback"]),
        manual_inspection_required=True,
        manual_inspection="Check the comparator and time window against the cited evidence. "
                          "Report cross-paper relationships and irrelevant links.",
    )
    return dict(questions=6, targets=6 * len(TARGETS), arms=arms, pairs=pairs, repair=repair)
