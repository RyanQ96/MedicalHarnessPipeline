"""Read-only two-reader measurement summary, separate from any certification decision.

Do not mix partial judgments. A valid observation is the writer of one complete
independent score vector. Never pool raw claims or use linked primary/peer as
extra raters. Bounds assume only that a missing score lies in [0,1].
"""

from math import isfinite
from statistics import mean

FIELDS = ("gnp", "gnr", "gnf1")


def per_answer(first, second):
    rows = [r for r in (first, second) if r is not None]
    for row in rows:
        if any(
            type(row.get(k)) not in (int, float) or not isfinite(row[k]) or not 0 <= row[k] <= 1
            for k in FIELDS
        ):
            raise ValueError("need a complete valid score vector or None")
        p, r, f = [row[k] for k in FIELDS]
        if abs(f - (2 * p * r / (p + r) if p + r else 0)) > 1e-10:
            raise ValueError("incoherent within-reader score")
    out = {"received": len(rows), "status": ("unobserved", "one_rating", "both_ratings")[len(rows)]}
    for k in FIELDS:
        values = [r[k] for r in rows]
        total = sum(values)
        out[k] = dict(
            raw=[None if x is None else x[k] for x in (first, second)],
            mean=mean(values) if len(values) == 2 else None,
            spread=abs(values[0] - values[1]) if len(values) == 2 else None,
            bounds=[total / 2, (total + (2 - len(values))) / 2],
        )
    return out


def historical():
    from scripts import ar2_diagnostics as d
    from scripts.ar2_localization import PIN
    from collections import Counter

    a = d.a
    out = {}
    for home, pin in [(a.old.H, a.BASE), (a.H, PIN)]:
        s = a.lock(home / "R", "study")
        r = a.lock(home / "R", "screen")
        if s["sha256"] != r["study"] or pin != r["sha256"]:
            raise ValueError("screen mismatch")
        keys, _ = d.index(s)
        presentations = {}
        for name, ids in keys.items():
            k = ids[0]
            pair = []
            for v in r["passes"]:
                p = v["lanes"]["resolved"]
                obj = p["full_and_ablation"].get(k)
                if (obj is None) != (k in p["issues"]):
                    raise ValueError("unexplained absence")
                pair.append(obj["full"]["metrics"] if obj is not None else None)
            presentations[name] = per_answer(*pair)
        counts = dict(Counter(row["status"] for row in presentations.values()))
        if counts["both_ratings"] != r["repeat"]["resolved"]["paired"]:
            raise ValueError("wrong denominators")
        out[home.name] = dict(counts=counts, example=presentations["93cb69"], source=pin)
    return out


if __name__ == "__main__":
    print(historical())
