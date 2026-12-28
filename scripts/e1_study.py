"""Prepare masked microcontrols and summarize complete paired readings only."""

import argparse
import itertools
from pathlib import Path
from statistics import mean
from collections import Counter

from spark2.e1 import (
    RULES,
    decode,
    encode,
    make_packet,
    read,
    read_votes,
    require,
    sha,
    verdict,
)

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/v2/results/e1_cross28"
SOURCES = ("core", "challenge")
METHODS = ("ir1", "judge3", "excerpt", "strict", "e1")
AXES = ("P", "R", "E", "C", "GP", "GR", "X")
SLOTS = list(itertools.product((0, 1), repeat=2))
PINS = [HERE / p for p in ("core.json", "challenge.json", "DESIGN.md")] + [
    ROOT / p
    for p in (
        "spark2/e1.py",
        "spark2/e1_rubrics.py",
        "spark2/e1_export.py",
        "scripts/e1_study.py",
    )
]


def mask(*key):
    return sha(encode(["cross28-fixed-v1", *key]))[:12]


def gold(case, v):
    g = dict(case["variants"][v]["gold"])
    n = len(case["variants"][v]["units"])
    for k, size in zip(
        "PREC", (n, len(case["facts"]), n, len(case["conflicts"])), strict=True
    ):
        require(len(g[k]) == size and set(g[k]) <= {0, 1}, "bad gold vector")
    require(all(i < n or not x for i, x in enumerate(g["R"])), "missing gold witness")
    g["GP"] = [p and e for p, e in zip(g["P"], g["E"], strict=True)]
    g["GR"] = [r and g["E"][i] for i, r in enumerate(g["R"])]
    g["X"] = [
        int(
            v == 1
            and case["name"] in ("filter-concordance", "direction-versus-significance")
        )
    ]
    return g


def cases():
    data = {}
    for section, count in zip(SOURCES, (20, 6), strict=True):
        batch = decode(read(HERE / (section + ".json")))
        require(len(batch) == count, "pair count")
        for c in batch:
            name = c["name"]
            require(
                len(c["variants"]) == 2 and name not in data and c["why"], "pair schema"
            )
            require(
                c["variants"][0]["sentences"] != c["variants"][1]["sentences"],
                "identical twins",
            )
            for v in range(2):
                gold(c, v)
            data[name] = (section, c)
    return data


def assignments(data, r):
    # Split each stratum in half before complementing twins. Preserve matched
    # question order across methods. Draw fresh order/IDs in the other replica.
    sides = {}
    for section in SOURCES:
        names = sorted(
            (n for n, (s, _) in data.items() if s == section),
            key=lambda n: mask("side", r, n),
        )
        sides.update({n: i % 2 for i, n in enumerate(names)})
    return sides


def render():
    data = cases()
    packets = {}
    for r, side in SLOTS:
        mapping = {}
        items = []
        for name, offset in assignments(data, r).items():
            v = offset ^ side
            case = data[name][1]
            variant = case["variants"][v]
            key = mask("id", name, r, v)
            mapping[key] = (name, v, r)
            items.append(
                dict(
                    id=key,
                    question=case["question"],
                    facts=case["facts"],
                    references=case["references"],
                    conflicts=case["conflicts"],
                    sentences=variant["sentences"],
                    units=variant["units"],
                )
            )
        items.sort(key=lambda x: x["id"])
        for rule in RULES:
            tag = mask("job", rule, r, side)
            packets[tag] = (make_packet(rule, items), mapping, rule)
    require(len(packets) == 12, "job collision")
    return packets


def freeze(packets):
    return dict(
        files={str(p.relative_to(ROOT)): sha(read(p)) for p in PINS},
        packets={tag: sha(x[0]) for tag, x in packets.items()},
    )


def collect(folder, packets):
    obs = {k: {} for k in METHODS}
    receipts = {}
    for tag, (original, mapping, rule) in packets.items():
        packet = read(folder / (tag + ".txt"))
        require(packet == original, "packet changed")
        votes = read(folder / (tag + ".jsonl"))
        receipts[tag] = sha(votes)
        actual, items, rows = read_votes(packet, votes)
        require(actual == rule, "wrong rubric")
        for item, row in zip(items, rows, strict=True):
            k = mapping[item["id"]]
            for mode in ((rule, "excerpt", "strict") if rule == "judge3" else (rule,)):
                require(k not in obs[mode], "duplicate rating")
                result = verdict(item, row, mode)
                result["X"] = [int(bool(result["X"]))]
                obs[mode][k] = result
    require(all(len(values) == 104 for values in obs.values()), "missing cells")
    return obs, receipts


def same(a, b):
    return all(a[k] == b[k] for k in "PRE")


def direction(a, b):
    return tuple((mean(a[k]) > mean(b[k])) - (mean(a[k]) < mean(b[k])) for k in "PRE")


def tabulate(data, obs):
    counts = Counter()
    for name, (_, case) in data.items():
        a, b = (gold(case, v) for v in (0, 1))
        expected = direction(a, b)
        stratum = "damage" if any(expected) else "invariant"
        for r in range(2):
            x, y = (obs[name, v, r] for v in (0, 1))
            counts[stratum + ".pairs"] += 1
            counts[stratum + ".direction"] += direction(x, y) == expected
            counts[stratum + ".exact"] += same(a, x) and same(b, y)
        for v, truth in enumerate((a, b)):
            x, y = (obs[name, v, r] for r in (0, 1))
            counts["variants"] += 1
            counts["agree"] += same(x, y)
            counts["exact"] += int(same(x, truth)) + int(same(y, truth))
            for k in AXES:
                for correct, l, h in zip(truth[k], x[k], y[k], strict=True):
                    counts[k + ".bits"] += 1
                    counts[k + ".agree"] += l == h
                    for got in (l, h):
                        counts[
                            k
                            + "."
                            + ("T" if got == correct else "F")
                            + ("P" if got else "N")
                        ] += 1
    return dict(counts)


def changes(data, old, new):
    # Discordant decisions on identical targets, split by gold and direction.
    out = Counter()
    for n, (_, c) in data.items():
        for v, r in SLOTS:
            g = gold(c, v)
            for k in AXES:
                for t, l, h in zip(g[k], old[n, v, r][k], new[n, v, r][k], strict=True):
                    if l != h:
                        out[
                            k
                            + (".FN" if t else ".FP")
                            + (".added" if l == t else ".fixed")
                        ] += 1
    return dict(out)


def aggregate(obs, receipts):
    out = dict(freeze=sha(read(HERE / "freeze.json")), receipts=receipts, sections={})
    for section in SOURCES:
        data = {n: t for n, t in cases().items() if t[0] == section}
        out["sections"][section] = {
            "counts": {m: tabulate(data, obs[m]) for m in METHODS},
            "changes": {
                m: changes(data, obs[m], obs["e1"]) for m in METHODS if m != "e1"
            },
        }
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["freeze", "pack", "aggregate"])
    p.add_argument("folder", type=Path, nargs="?")
    a = p.parse_args()
    packets = render()
    pins = freeze(packets)
    if a.action == "freeze":
        with (HERE / "freeze.json").open("x") as f:
            print(encode(pins), file=f)
        return
    require(pins == decode(read(HERE / "freeze.json")), "input or script drift")
    require(a.folder is not None, "private folder required")
    if a.action == "pack":
        a.folder.mkdir(mode=0o700, parents=True, exist_ok=False)
        for tag, (packet, mapping, rule) in sorted(packets.items()):
            (a.folder / (tag + ".txt")).write_text(packet, encoding="utf-8")
            print(tag, rule, next(iter(mapping.values()))[-1], len(mapping))
    else:
        print(encode(aggregate(*collect(a.folder, packets))))


if __name__ == "__main__":
    main()
