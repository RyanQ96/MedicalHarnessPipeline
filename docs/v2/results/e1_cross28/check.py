"""Verify the freeze, reconcile pooled counts, print accuracy without private files."""

from collections import Counter
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from scripts.e1_study import (
    AXES,
    HERE,
    METHODS,
    SOURCES,
    cases,
    decode,
    direction,
    freeze,
    gold,
    read,
    render,
    require,
    sha,
)


def check_section(section, pools):
    cases_here = [c for s, c in cases().values() if s == section]
    target = [gold(c, v) for c in cases_here for v in (0, 1)]
    invariants = sum(
        not any(direction(a, b)) for a, b in zip(target[::2], target[1::2], strict=True)
    )
    n = len(target)
    require(set(pools["counts"]) == set(METHODS), "missing method")
    require(set(pools["changes"]) == set(METHODS) - {"e1"}, "missing comparison")
    for table in pools.values():
        for counts in table.values():
            require(
                all(type(x) is int and x >= 0 for x in counts.values()), "bad count"
            )
    for method, data in pools["counts"].items():
        d = Counter(data)
        require(
            d["variants"] == n and d["agree"] <= n and d["exact"] <= 2 * n,
            "variant count",
        )
        for stratum, size in (
            ("damage", n - 2 * invariants),
            ("invariant", 2 * invariants),
        ):
            require(
                d[stratum + ".exact"]
                <= d[stratum + ".direction"]
                <= d[stratum + ".pairs"]
                == size,
                "pair count or ordering",
            )
        exact_pairs = sum(d[k + ".exact"] for k in ("damage", "invariant"))
        require(
            2 * exact_pairs <= d["exact"] <= n + exact_pairs,
            "inconsistent exact counts",
        )
        for k in AXES:
            pos = sum(sum(t[k]) for t in target)
            size = sum(len(t[k]) for t in target)
            require(d[k + ".bits"] == size and d[k + ".agree"] <= size, "axis size")
            require(d[k + ".TP"] + d[k + ".FN"] == 2 * pos, "gold positive count")
            require(
                d[k + ".TN"] + d[k + ".FP"] == 2 * (size - pos), "gold negative count"
            )
            errors = d[k + ".FP"] + d[k + ".FN"]
            discordant = size - d[k + ".agree"]
            require(
                discordant <= errors <= 2 * size - discordant
                and (errors - discordant) % 2 == 0,
                "impossible reader agreement",
            )
            if method != "e1":
                delta = Counter(pools["changes"][method])
                new = Counter(pools["counts"]["e1"])
                for err in ("FP", "FN"):
                    field = k + "." + err
                    added = delta[field + ".added"]
                    fixed = delta[field + ".fixed"]
                    require(
                        d[field] + added - fixed == new[field]
                        and fixed <= d[field]
                        and added <= new[field],
                        "matched transition mismatch",
                    )


def load():
    obj = decode(read(HERE / "aggregate.json"))
    pins = decode(read(HERE / "freeze.json"))
    require(
        pins == freeze(render()) and sha(read(HERE / "freeze.json")) == obj["freeze"],
        "pin drift",
    )
    require(
        obj["receipts"].keys() == pins["packets"].keys()
        and len(set(obj["receipts"].values())) == 12
        and all(re.fullmatch("[0-9a-f]{64}", x) for x in obj["receipts"].values()),
        "receipts",
    )
    require(set(obj["sections"]) == set(SOURCES), "incomplete sections")
    for section, counts in obj["sections"].items():
        check_section(section, counts)
    return obj["sections"]


def combine(sections):
    return {
        group: {
            m: sum((Counter(s[group][m]) for s in sections.values()), Counter())
            for m in sections[SOURCES[0]][group]
        }
        for group in ("counts", "changes")
    }


def gate(pooled):
    """Frozen shadow gate. Report blocked dimensions separately."""
    results = {}
    new = Counter(pooled["counts"]["e1"])
    for base in ("ir1", "judge3"):
        old = Counter(pooled["counts"][base])
        transitions = Counter(pooled["changes"][base])
        losses = [k for k in ("exact", "invariant.exact", "agree") if new[k] < old[k]]
        losses.extend(
            k + ".FP"
            for k in ("P", "R", "E", "GP", "GR")
            if transitions[k + ".FP.added"]
        )
        results[base] = (
            ", ".join(losses)
            if losses
            else "tie" if new["exact"] == old["exact"] else "clear"
        )
    return results


def ratio(num, den):
    return f"{num}/{den}" if den else "n/a"


def report(label, pooled):
    print("\n" + label)
    print(
        "mode      PRE-exact repeat inv-dir inv-exact damage-dir damage-exact "
        + " ".join(AXES)
    )
    for method in METHODS:
        d = Counter(pooled["counts"][method])
        pairs = [
            ratio(d[z + "." + test], d[z + ".pairs"])
            for z in ("invariant", "damage")
            for test in ("direction", "exact")
        ]
        axes = [ratio(d[k + ".TP"] + d[k + ".TN"], 2 * d[k + ".bits"]) for k in AXES]
        print(
            f"{method:9}",
            ratio(d["exact"], 2 * d["variants"]),
            ratio(d["agree"], d["variants"]),
            *pairs,
            *axes,
        )
    print(
        "axis    method     TP FN TN FP repeat E1-added-FP/E1-fixed-FP E1-added-FN/E1-fixed-FN"
    )
    for k in AXES:
        for method in METHODS:
            d = Counter(pooled["counts"][method])
            delta = Counter(pooled["changes"].get(method, {}))
            print(
                f"{k:7} {method:10}",
                *(d[k + "." + suffix] for suffix in ("TP", "FN", "TN", "FP")),
                ratio(d[k + ".agree"], d[k + ".bits"]),
                *(
                    f"{delta[k+'.'+err+'.added']}/{delta[k+'.'+err+'.fixed']}"
                    for err in ("FP", "FN")
                ),
            )


def check_paths(pooled):
    obj = decode(read(HERE / "paths.json"))
    require(
        obj["aggregate_sha256"] == sha(read(HERE / "aggregate.json")),
        "different pooled inputs",
    )
    require(set(obj["counts"]) == {"e1", "ir1", "judge3"}, "missing path audit")
    for method, d in obj["counts"].items():
        counts = pooled["counts"][method]
        require(all(type(x) is int and x >= 0 for x in d.values()), "bad path count")
        n = d["variants"]
        require(
            n == counts["variants"] and d["targets"] == counts["R.bits"],
            "wrong path totals",
        )
        require(
            d["same_groups"] <= d["targets"]
            and n - d["R"] <= d["targets"] - d["same_groups"],
            "inconsistent groups",
        )
        require(
            all(d["identical"] <= d[k] <= n for k in "PRECX"),
            "inconsistent path agreement",
        )
        require(d["missing"] == counts["R.TN"] + counts["R.FN"], "wrong missing proofs")
        require(
            sum(d[k] for k in ("alternatives", "joint", "single", "missing"))
            == 2 * d["targets"],
            "proof count",
        )
        require(
            d["multi_source_claims"] <= counts["E.TP"] + counts["E.FP"],
            "wrong multisource count",
        )
    return obj["counts"]


def main():
    sections = load()
    for name in SOURCES:
        report(name, sections[name])
    pooled = combine(sections)
    report("combined", pooled)
    print("Shadow gate (clear / tie / blocked dimensions)", gate(pooled))
    print(
        "Exploratory structural agreement (variants, targets with identical R groups)"
    )
    for name, d in check_paths(pooled).items():
        print(
            name,
            ratio(d["identical"], d["variants"]),
            ratio(d["same_groups"], d["targets"]),
        )


if __name__ == "__main__":
    main()
