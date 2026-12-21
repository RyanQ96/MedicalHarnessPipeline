"""Re-run the E-05 software grid with every independent binary reference-match mask.

Not a new semantic board. All ordinary facts, no special/excluded targets. A reverse yes
is represented by one valid reference position; its ID cannot affect the yes/no count.
"""

from collections import Counter
from itertools import permutations, product
from fractions import Fraction
from medharness import benchmark_directional as d, benchmark_metrics as b
from scripts.e05_counter_properties import families, run as old_run, require


def verify():
    old = old_run()
    require(
        b._digest(old) == "518b6dc2ce92480244f3e44c03622747eb0489f385460f732247b274661a85c6",
        "old grid changed",
    )
    totals = Counter(
        graphs=0,
        states=0,
        comparisons=0,
        calculations=0,
        id_sensitive=0,
        precision_gains=0,
        recall_gains=0,
        f1_gains=0,
    )
    for n, t in product(range(1, 4), range(1, 3)):
        case = dict(facts=[dict(id=str(i), kind="nuggets") for i in range(t)], conflicts=[])
        orders = list(permutations(range(n)))
        for graph in product(families(n), repeat=t):
            totals["graphs"] += 1
            for matched in range(1 << n):
                scores = {}
                for good in range(1 << n):
                    totals["states"] += 1
                    expected_p = Fraction((matched & good).bit_count(), n)
                    expected_r = Fraction(sum(any(g & good == g for g in family) for family in graph), t)
                    expected_f = (
                        2 * expected_p * expected_r / (expected_p + expected_r)
                        if expected_p and expected_r
                        else Fraction()
                    )
                    observed = set()
                    for order in orders:
                        first = dict(
                            claims=[
                                dict(id=i, duplicate_of=0, supported=bool(good & (1 << src)))
                                for i, src in enumerate(order, 1)
                            ],
                            events=[],
                        )
                        p = dict(
                            claims=[
                                dict(
                                    claim=i,
                                    groups=[[1]] if matched & (1 << src) else [],
                                    reason="fixed reverse decision",
                                )
                                for i, src in enumerate(order, 1)
                            ]
                        )
                        r = dict(
                            facts=[
                                dict(
                                    target=i,
                                    groups=[
                                        dict(
                                            claims=[
                                                j for j, src in enumerate(order, 1) if g & (1 << src)
                                            ],
                                            minimal=True,
                                            all_qualifiers=True,
                                            same_study=True,
                                        )
                                        for g in family
                                    ],
                                    reason="fixed forward graph",
                                )
                                for i, family in enumerate(graph, 1)
                            ],
                            conflicts=[],
                        )
                        counts = d.count(case, first, p, r)["counts"]
                        metrics = b._metrics(counts)
                        triple = tuple(metrics[x] for x in ("gnp", "gnr", "gnf1"))
                        require(
                            all(
                                abs(v - float(exp)) < 1e-12
                                for v, exp in zip(
                                    triple, (expected_p, expected_r, expected_f), strict=True
                                )
                            ),
                            "closed-form mismatch",
                        )
                        observed.add(triple)
                        totals["calculations"] += 1
                    totals["id_sensitive"] += len(observed) > 1
                    scores[good] = observed.pop()
                for before, values in scores.items():
                    for i in range(n):
                        if before & (1 << i):
                            after = scores[before ^ (1 << i)]
                            totals["comparisons"] += 1
                            for k, x, y in zip(
                                ("precision_gains", "recall_gains", "f1_gains"),
                                values,
                                after,
                                strict=True,
                            ):
                                totals[k] += y > x
    require(
        totals["graphs"] == old["totals"]["graphs"]
        and all(totals[k] == 0 for k in ("id_sensitive", "precision_gains", "recall_gains", "f1_gains")),
        "directional property failure",
    )
    return dict(old=old["totals"], directional=dict(totals))


if __name__ == "__main__":
    print(b._json(verify()))
