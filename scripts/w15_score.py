"""Paired marginal outcomes. Never attribute coverage based on support labels alone."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys

from medharness.evaluate import digest
from medharness.reconsider import CHECK, WRITE, STOP


def tokens(events):
    return sum(e["usage"]["prompt"] + e["usage"]["completion"] for e in events if e.get("usage"))


def summarize(root):
    def load(name):
        return json.loads((root / name).read_text())

    x, y, sx, sy = [load(k+".json") for k in ("x", "y", "subx", "suby")]
    support, limits, key = [load(k+".json") for k in ("support", "limits", "case-map")]
    samples = {(v["path"], v["action"]): k for k, v in key.items()}
    if x.keys() != y.keys() or x.keys() != key.keys() or len(samples) != len(key):
        raise ValueError("Review coverage mismatch")
    old = json.loads(Path("docs/results/w14/w14.json").read_text())
    old_votes = {q["id"]: q["arms"] for q in old["questions"]}
    files = sorted((root/"replay").glob("*.json"))
    if {f.name for f in files} != set(limits) or len(files) != 54:
        raise ValueError("Incomplete replay")
    rows = []
    for path in files:
        r = json.loads(path.read_text())
        actions = r["actions"]
        for selector in ("check", "write", "rule", "model"):
            a = dict(check=CHECK, write=WRITE, **r["choices"])[selector]
            a = a if a in actions else STOP
            outcome = actions[a]
            case = samples.get((path.name, a))
            check = limits[path.name][a]
            ids = [digest(add["audit"]) for add in outcome["additions"]]
            if (ids != (key[case]["ids"] if case else []) or len(ids) != len(check["keep"])
                    or len(check["events"]) != len(ids)):
                raise ValueError("Mismatched additions")
            cost = tokens(outcome["events"]) + (tokens(r["events"]) if selector == "model" else 0)
            for stage in ("linked", "confirmed"):
                kept = check["keep"] if stage == "confirmed" else [True]*len(ids)
                added = sum(kept)
                gains = set()
                ratings = Counter()
                if added:
                    if any(len(v[case]["quality"]) != len(ids) for v in (x, y)):
                        raise ValueError("Missing candidate review")
                    for i, keep in enumerate(kept):
                        if keep:
                            labels = [v[case]["quality"][i] for v in (x, y)]
                            ratings[labels[0] if labels[0] == labels[1] else "disputed"] += 1
                    one, two = x[case], y[case]
                    if not all(kept):
                        sub = "s"+case[1:]
                        one, two = sx[sub], sy[sub]
                    gains = set(one["new"]) & set(two["new"])
                    votes = old_votes[r["id"]][r["base"]]["votes"]
                    if any(not 1 <= k <= len(votes) or votes[k-1] == 2 for k in gains):
                        raise ValueError("Not an incremental target")
                full = sum(support[k]["support"] == "full" for k, keep in zip(ids, kept) if keep)
                rows.append(dict(base=r["base"], stage=stage, selector=selector, question=r["id"], action=a,
                                 changed=int(bool(added)), added=added, full=full, gain=len(gains),
                                 targets=" ".join(map(str, sorted(gains))), useful=ratings["useful"],
                                 outside=ratings["outside"], unsupported=ratings["unsupported"],
                                 other=added-sum(ratings[k] for k in ("useful", "outside", "unsupported")),
                                 tokens=cost+(tokens(check["events"]) if stage == "confirmed" else 0)))
    summary = []
    for base in ("A", "B2", "C1"):
        for stage in ("linked", "confirmed"):
            for selector in ("check", "write", "rule", "model"):
                group = [r for r in rows if (r["base"], r["stage"], r["selector"]) == (base, stage, selector)]
                if len({r["question"] for r in group}) != 18:
                    raise ValueError("Incomplete arm")
                counts = {k: sum(r[k] for r in group) for k in
                          ("changed", "added", "full", "gain", "useful", "outside", "unsupported", "other", "tokens")}
                summary.append(dict(base=base, stage=stage, selector=selector, n=len(group), **counts,
                                    actions=dict(Counter(r["action"] for r in group))))
    return rows, summary


if __name__ == "__main__":
    root = Path(sys.argv[1])
    rows, report = summarize(root)
    (root/"summary.json").write_text(json.dumps(report, indent=2))
    with (root/"paired.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for r in report:
        print(r["base"], r["stage"], r["selector"], r["changed"], r["added"], r["full"],
              r["gain"], r["useful"], r["outside"], r["unsupported"], r["tokens"], r["actions"])
