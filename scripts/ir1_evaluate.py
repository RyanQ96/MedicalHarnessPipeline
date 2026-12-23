"""Independent complete rating adapter. No ranking gate inside measurement."""

from scripts import ir1_room as room, directional_eval as ev
from scripts.benchmark_registry import check
from medharness import benchmark_metrics as b


def packet(case):
    d = case["data"]
    check(
        case["status"] == "answered" and all(x["kind"] == "nuggets" for x in case["facts"]),
        "IR1 is for answered, unexcluded development cases",
    )
    check(
        case["cca"] in ("positive", "negative")
        and (case["cca"] == "positive") == bool(case["conflicts"]),
        "unexpected developer CCA annotation",
    )
    check(
        case["facts"]
        and all(len({r["id"] for r in case[k]}) == len(case[k]) for k in ("facts", "conflicts")),
        "invalid targets",
    )
    targets = lambda k: [dict(id=i, text=f["text"]) for i, f in enumerate(case[k], 1)]
    return dict(
        question=case["question"],
        answer=ev._text_only(d),
        links=[x["refs"] for x in d["sentences"]],
        excerpts=d["excerpts"],
        bibliography=d["bibliography"],
        facts=targets("facts"),
        conflicts=targets("conflicts"),
    )


def independent(case, u, m, e, out, withdraw):
    # Compute from the original arrays, before D1 conversion and irrespective of labels on other occurrences.
    roots = {}
    live = {}
    unsupported = 0
    for i, (c, decision) in enumerate(zip(u[0], e, strict=True), 1):
        root = c[3] or i
        roots[i] = root
        if decision[1] and not (withdraw and decision[2]):
            live.setdefault(root, i)
        else:
            unsupported += 1
    matches = {
        i: sorted(sorted(case["facts"][t - 1]["id"] for t in group) for group in choices)
        for i, choices, _, _ in m[0]
        if choices and i in live
    }
    actual = {
        r["claim"]: sorted(sorted(g) for g in r["references"]) for r in out["precision_credit"]
    }
    check(
        matches == actual
        and len(matches) == len(out["precision_credit"])
        and all(live[x["claim"]] == x["occurrence"] for x in out["precision_credit"]),
        "P proof mismatch",
    )
    forward = {}
    for j, groups, why in m[1]:
        proofs = [
            sorted(live[t] for t in group) for group in groups if all(t in live for t in group)
        ]
        if proofs:
            forward[case["facts"][j - 1]["id"]] = sorted(proofs)
    check(forward == out["covered_by"], "R proof mismatch")
    events = {case["conflicts"][j - 1]["id"]: v for j, v, _ in m[2] if v}
    check(events == out["conflicts_by"], "event mismatch")
    c = out["counts"]
    counts = dict(
        output=len(roots),
        matched=len(matches),
        reference=len(case["facts"]),
        covered=len(forward),
        unsupported=unsupported,
        duplicates=len(roots) - len(set(roots.values())),
        neutralized=0,
    )
    if "tp" in c:
        counts.update(
            tp=len(events), fp=len(u[1]) - len(events), fn=len(case["conflicts"]) - len(events)
        )
    check(all(c[k] == v for k, v in counts.items()), "count mismatch")
    p = len(matches) / len(roots)
    r = len(forward) / len(case["facts"])
    f = 2 * p * r / (p + r) if p + r else 0
    check(
        all(abs(out["metrics"][k] - v) < 1e-12 for k, v in [("gnp", p), ("gnr", r), ("gnf1", f)]),
        "metric mismatch",
    )


def evaluate(case, u, m, e):
    item = packet(case)
    room.check_u(item, u)
    room.check_m(item, u, m)
    room.check_e(item, u, e)
    claims = [
        dict(id=i, sentence=n, quote=quote, text=text, duplicate_of=dup)
        for i, (n, quote, text, dup, _, _) in enumerate(u[0], 1)
    ]
    events = [
        dict(claims=[c], **dict(claims[c - 1], id=i, duplicate_of=dup))
        for i, (c, dup) in enumerate(u[1], 1)
    ]
    units = dict(
        claims=claims,
        events=events,
        nonclaims=[dict(sentence=n, reason=z) for n, z in u[2]],
        flags=[],
    )
    witnesses = lambda v: [dict(ref=k, quote=q) for k, q in v]
    # One authoritative map per independent reading; no semantic comparisons across readers here.
    support = dict(
        claims=[
            dict(
                claim=i,
                duplicate_of=claims[i - 1]["duplicate_of"],
                supported=bool(w),
                evidence=witnesses(w),
                labels=witnesses(l),
                reason=y,
            )
            for i, w, l, y in e
        ],
        flags=[],
    )
    precision = dict(claims=[dict(claim=i, groups=g, reason=y) for i, g, side, y in m[0]], flags=[])
    recall = dict(
        facts=[
            dict(
                target=j,
                groups=[
                    dict(claims=g, all_qualifiers=True, minimal=True, same_study=True) for g in gs
                ],
                reason=y,
            )
            for j, gs, y in m[1]
        ],
        conflicts=[dict(target=j, event=i, reason=y) for j, i, y in m[2]],
        flags=[],
    )
    views = dict(support=support, precision=precision, recall=recall)
    for name, x in dict(units=units, **views).items():
        b._validate(x, ev.SCHEMAS[name])
    result = ev._evaluate(case, units, views)
    for name in ("full", "reported_label_ablation"):
        independent(case, u, m, e, result[name], name != "full")
    return dict(units=units, views=views, result=result)
