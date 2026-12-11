"""Development diagnostics from the SPARK pilot (audit / score / gains). All metrics are local proxies.

Vendored from SPARK_Pilot/pilot.py (unchanged logic) so the harness and the CLI share one implementation.
"""
import argparse
import json
import math
from collections import Counter
from statistics import mean


def load(path):
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    if not rows:
        raise ValueError("Empty input")
    return rows


def audit(rows):
    counts, warnings, seen = Counter(), [], set()
    for row in rows:
        q = row["metadata"]["info_need_id"]
        issues = []
        if q in seen:
            issues.append("duplicate question")
        seen.add(q)
        counts["questions"] += 1
        ids = set()
        for ref in row["references"]:
            counts["references"] += 1
            rid = str(ref["reference_id"])
            if not rid or rid in ids:
                issues.append(f"missing or duplicate reference id {rid}")
            ids.add(rid)
            keys = [k for k in ("citation", "record_id") if ref.get(k)]
            if len(keys) != 1:
                issues.append(f"expected one citation field for {rid}")
            for k in keys:
                counts[k] += 1
            excerpt = ref.get("ref_excerpt", "").strip().lower()
            if not excerpt or "text excerpt not included" in excerpt or excerpt in {"placeholder", "todo"}:
                counts["missing_or_placeholder_excerpts"] += 1
                issues.append(f"missing excerpt {rid}")
        for entry in row["sentences"]:
            for name, sentence in entry.items():
                counts["sentence_entries"] += 1
                refs = set(map(str, sentence["supported_citations"]))
                if not refs:
                    counts["uncited_entries"] += 1
                    issues.append(f"{name} has no citation")
                if refs - ids:
                    counts["dangling_links"] += len(refs - ids)
                    issues.append(f"{name} has unknown references {sorted(refs - ids)}")
        if issues:
            warnings.append(dict(q=q, issues=issues))
    return dict(counts=counts, warnings=warnings)


FIELDS = "output matched reference covered tp fp fn".split()


def metrics(r, empty):
    if any(type(r[k]) is not int or r[k] < 0 for k in FIELDS):
        raise ValueError("Expected nonnegative integer counts")
    if not r["reference"] or r["matched"] > r["output"] or r["covered"] > r["reference"]:
        raise ValueError("Impossible nugget counts")
    if bool(r["matched"]) != bool(r["covered"]):
        raise ValueError("Matched and covered must both be positive or both zero")
    p = r["matched"] / r["output"] if r["output"] else 0
    recall = r["covered"] / r["reference"]
    denom = 2*r["tp"] + r["fp"] + r["fn"]
    return dict(gnp=p, gnr=recall, gnf1=2*p*recall/(p+recall) if p+recall else 0,
                cca=2*r["tp"]/denom if denom else float(empty))


def score(rows, empty, weights):
    if len({r["q"] for r in rows}) != len(rows):
        raise ValueError("Score one run with unique questions")
    ms = [metrics(r, empty) for r in rows]
    macro = {k: mean(x[k] for x in ms) for k in ms[0]}
    pooled = metrics({k: sum(r[k] for r in rows) for k in FIELDS}, empty)
    for summary in (macro, pooled):
        summary["proxy_t2qs"] = {str(w): w*summary["gnf1"]+(1-w)*summary["cca"] for w in weights}
    return dict(n=len(rows), empty_conflict=empty, macro=macro, pooled=pooled)


def gains(rows, empty, weights, penalty):
    groups = {}
    for r in rows:
        group = groups.setdefault((r["q"], r["state"], r["seed"]), {})
        action = r["action"]
        if action in group:
            raise ValueError("Duplicate action in matched group")
        if not math.isfinite(r["cost"]) or r["cost"] < 0:
            raise ValueError("Invalid cost")
        group[action] = r
    out = []
    for (q, state, seed), group in groups.items():
        if "STOP" not in group or len(group) < 2:
            raise ValueError("Each group requires STOP and at least one alternative")
        base = group["STOP"]
        b = metrics(base, empty)
        for action, r in group.items():
            if action == "STOP":
                continue
            if (r["reference"], r["tp"]+r["fn"]) != (base["reference"], base["tp"]+base["fn"]):
                raise ValueError("Branches must share gold counts")
            m = metrics(r, empty)
            dg, dc = m["gnf1"]-b["gnf1"], m["cca"]-b["cca"]
            cost = r["cost"]-base["cost"]
            out.append(dict(q=q, state=state, seed=seed, action=action, delta_gnf1=dg,
                            delta_cca=dc, delta_cost=cost,
                            net_gain={str(w): w*dg+(1-w)*dc-penalty*cost for w in weights}))
    return dict(empty_conflict=empty, penalty=penalty, pairs=out)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    for cmd in ("audit", "score", "gains"):
        s = sub.add_parser(cmd)
        s.add_argument("path")
        if cmd != "audit":
            s.add_argument("--empty", required=True, type=int, choices=(0, 1),
                           help="Conflict F1 when neither gold nor predicted conflicts exist")
            s.add_argument("--weights", type=float, nargs="+", default=[0, .25, .5, .75, 1])
        if cmd == "gains":
            s.add_argument("--penalty", type=float, required=True, help="Utility penalty per cost unit")
    a = p.parse_args()
    if any(not 0 <= w <= 1 for w in getattr(a, "weights", [])):
        p.error("Weights must be in [0,1]")
    if a.command == "gains" and (not math.isfinite(a.penalty) or a.penalty < 0):
        p.error("Penalty must be finite and nonnegative")
    try:
        rows = load(a.path)
        if a.command == "audit":
            result = audit(rows)
        elif a.command == "score":
            result = score(rows, a.empty, a.weights)
        else:
            result = gains(rows, a.empty, a.weights, a.penalty)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
