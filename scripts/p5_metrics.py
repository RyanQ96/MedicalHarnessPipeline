"""P5 readout from validated, unmasked ballots. Pure CPU, no file or model access.

Each question carries a mapping of arm labels to visible/prose digests, phase-one
answer ballots (first) and target lists (second), each ordered by reader. Target
positions have already been restored to the canonical order for each reader.
All pairs are oriented left versus right in lexical arm order, including raw
versus admitted where present. A gain belongs to the left arm.
"""

from collections import Counter, defaultdict
from itertools import combinations


DIMENSIONS = ("direct", "coverage", "order", "reference", "concise")
TARGETS = ("t1", "t2", "t3", "t4")
METRICS = ("first", "second", "credited", "grounded", "shared", "strict")
OUTCOMES = ("wins", "losses", "ties", "split", "abstain")


def _tally(values, labels=()):
    counts = Counter(values)
    return {v: counts[v] for v in dict.fromkeys((*labels, *sorted(counts)))}


def _groups(ballot, eligible):
    groups = ballot["groups"]
    if groups is None:
        return set()
    return {tuple(sorted(g)) for g in groups if g and eligible.issuperset(g)}


def _score_arm(arm):
    left, right = arm["first"]
    votes = (left, right)
    readings = arm["second"]
    if len(readings) != 2 or any(len(r) != len(TARGETS) for r in readings):
        raise ValueError("Require two aligned sets of four target ballots")
    sentences = list(zip(left["sentences"], right["sentences"], strict=True))
    full = [{i for i, v in enumerate(reader["sentences"], 1) if v["support"] == "full"}
            for reader in votes]
    supported = full[0] & full[1]
    flags = {field: [{i for i, v in enumerate(reader["sentences"], 1) if v[field]}
                     for reader in votes] for field in ("misbound", "overreach")}
    clean = supported.difference(*flags["misbound"], *flags["overreach"])
    hits = {metric: [] for metric in METRICS}
    unresolved, split, own, reasons = [], [], [[], []], {}
    for key, a, b in zip(TARGETS, *readings, strict=True):
        pair = (a, b)
        reasons[key] = [vote["why"] for vote in pair]
        if any(v["groups"] is None for v in pair):
            unresolved.append(key)
        elif bool(a["groups"]) != bool(b["groups"]):
            split.append(key)
        for i, vote in enumerate(pair):
            if vote["groups"]:
                hits[METRICS[i]].append(key)
            if _groups(vote, full[i]):
                own[i].append(key)
        if a["groups"] and b["groups"]:
            hits["credited"].append(key)
            ga, gb = (_groups(v, supported) for v in pair)
            if ga and gb:
                hits["grounded"].append(key)
            if ga & gb:
                hits["shared"].append(key)
            if all(_groups(v, clean) for v in pair):
                hits["strict"].append(key)
    counts = dict(questions=1, targets=len(TARGETS), empty=int(not sentences),
                  sentences=len(sentences), supported=len(supported),
                  unsupported=len(sentences) - len(supported),
                  support_uncertain=sum(any(v["support"] == "uncertain" for v in pair)
                                        for pair in sentences),
                  support_disagreement=sum(a["support"] != b["support"] for a, b in sentences),
                  unresolved=len(unresolved), split=len(split),
                  **{name: len(ids) for name, ids in hits.items()})
    for field, (a, b) in flags.items():
        counts[field + "_any"] = len(a | b)
        counts[field + "_both"] = len(a & b)
    readers = []
    for i, vote in enumerate(votes):
        readers.append(dict(rank=vote["rank"], relation=vote["relation"],
                            dimensions={k: vote[k] for k in DIMENSIONS},
                            support=[v["support"] for v in vote["sentences"]],
                            misbound=sorted(flags["misbound"][i]), overreach=sorted(flags["overreach"][i]),
                            own_grounded=own[i],
                            groups=[v["groups"] for v in readings[i]], why=vote["why"]))
    return dict(stats=counts, **hits, supported=sorted(supported), clean=sorted(clean),
                split=split, unresolved=unresolved, readers=readers, target_reasons=reasons)


def _ordinal(values):
    present = [x for x in values if x is not None]
    return dict(counts=_tally(map(str, present), ("0", "1", "2")),
                rated=len(present), unresolved=len(values) - len(present))


def _arm_summary(answers):
    totals = {k: sum(a["stats"][k] for a in answers) for k in answers[0]["stats"]}
    separate = []
    for i in range(2):
        readers = [a["readers"][i] for a in answers]
        separate.append(dict(
            credit=totals[METRICS[i]], own_grounded=sum(len(r["own_grounded"]) for r in readers),
            abstained_targets=sum(g is None for r in readers for g in r["groups"]),
            rank_abstentions=sum(r["rank"] is None for r in readers),
            support=_tally((s for r in readers for s in r["support"]),
                           ("full", "partial", "none", "contradicted", "uncertain")),
            misbound=sum(len(r["misbound"]) for r in readers),
            overreach=sum(len(r["overreach"]) for r in readers),
            dimensions={k: _ordinal([r["dimensions"][k] for r in readers]) for k in DIMENSIONS},
            relation=_tally((r["relation"] for r in readers),
                            ("valid", "missing", "invalid", "na", "uncertain"))))
    return dict(**totals, readers=separate)


def _direction(a, b, *, low):
    if a is None or b is None:
        return "abstain"
    if a == b:
        return "ties"
    return "wins" if (a < b) == low else "losses"


def _agree(decisions):
    a, b = decisions
    if "abstain" in decisions:
        return "abstain"
    return a if a == b else "split"


def _content(x, y, a, b):
    if x["prose"] == y["prose"]:
        return "same_prose"
    groups = [(v.get("content_group"), w.get("content_group"))
              for v, w in zip(x["first"], y["first"], strict=True)]
    if any(not g or not h for g, h in groups):
        return "unassessed"
    if not all(g == h for g, h in groups):
        return "not_equivalent"
    if a["grounded"] != b["grounded"]:
        return "different_targets"
    for arm in (a, b):
        if (arm["stats"]["empty"] or len(arm["clean"]) != arm["stats"]["sentences"]
                or any(r["relation"] not in ("valid", "na") for r in arm["readers"])):
            return "safety_or_relation"
    return "eligible"


def _drift(a, b):
    gained, lost = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    return dict(gained=gained, lost=lost, delta=len(gained) - len(lost))


def _pair(left, right, raw, scored):
    x, y = raw[left], raw[right]
    a, b = scored[left], scored[right]
    duplicate = x["visible"] == y["visible"]
    votes = list(zip(x["first"], y["first"], strict=True))
    rank_votes = [_direction(v["rank"], w["rank"], low=True) for v, w in votes]
    outcome = "ties" if duplicate else _agree(rank_votes)
    return dict(left=left, right=right, duplicate=duplicate, same_prose=x["prose"] == y["prose"],
                preference=outcome, reader_preferences=rank_votes, content=_content(x, y, a, b),
                dimensions={k: _agree([_direction(v[k], w[k], low=False) for v, w in votes])
                            for k in DIMENSIONS},
                drift={k: _drift(a[k], b[k]) for k in METRICS})


def _drift_summary(changes):
    deltas = [v["delta"] for v in changes]
    return dict(gained=sum(len(v["gained"]) for v in changes),
                lost=sum(len(v["lost"]) for v in changes), delta=sum(deltas),
                wins=sum(d > 0 for d in deltas), losses=sum(d < 0 for d in deltas),
                ties=deltas.count(0), swaps=sum(v["delta"] == 0 and bool(v["gained"]) for v in changes))


def _pair_summary(left, right, pairs):
    equivalent = [p for p in pairs if p["content"] == "eligible"]
    return dict(left=left, right=right, questions=len(pairs), targets=len(pairs) * len(TARGETS),
                identical_visible=sum(r["duplicate"] for r in pairs),
                identical_prose=sum(r["same_prose"] for r in pairs),
                preference=_tally((r["preference"] for r in pairs), OUTCOMES),
                content=_tally((r["content"] for r in pairs), ("eligible", "unassessed")),
                same_content_preference=_tally((r["preference"] for r in equivalent), OUTCOMES),
                dimensions={k: _tally((r["dimensions"][k] for r in pairs), OUTCOMES)
                            for k in DIMENSIONS},
                drift={k: _drift_summary([r["drift"][k] for r in pairs]) for k in METRICS})


def evaluate(items):
    """Aggregate validated questions. Missing arms do not enter that pair's denominator.

    Targets are identified within a question by position t1 through t4. A tied
    target count can hide simultaneous gains and losses. See items[].pairs[].drift.
    Abstentions are retained in denominators and counted separately from splits.
    """
    arms, pairs = defaultdict(list), defaultdict(list)
    seen, detail = set(), []
    for item in items:
        q, raw = item["question_sha256"], item["arms"]
        if q in seen or not raw:
            raise ValueError("Duplicate question or empty arm collection")
        seen.add(q)
        scored = {k: _score_arm(raw[k]) for k in sorted(raw)}
        comparisons = []
        for name, a in scored.items():
            arms[name].append(a)
        for left, right in combinations(scored, 2):
            comparison = _pair(left, right, raw, scored)
            pairs[left, right].append(comparison)
            comparisons.append(comparison)
        detail.append(dict(question_sha256=q, arms=scored, pairs=comparisons))
    return dict(questions=len(seen), targets=len(seen) * len(TARGETS),
                arms={k: _arm_summary(arms[k]) for k in sorted(arms)},
                pairs=[_pair_summary(a, b, pairs[a, b]) for a, b in sorted(pairs)],
                items=detail)
