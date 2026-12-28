"""Paired sensitivity or generation contrast from two locked, complete runs."""

import argparse
import json
from pathlib import Path
from statistics import mean

from spark2.e1 import METRICS, decode, read, require, score, unpack


def _load(folder, lock):
    result = score(folder, lock)
    file = decode(read(folder / "manifest.json"))
    _, items = unpack(read(folder / "r1.txt"))
    targets = {
        file["readers"]["r1"]["mapping"][x["id"]]: {
            k: x[k] for k in ("question", "facts", "conflicts")
        }
        for x in items
    }
    return result, file, targets


def paired(left, left_lock, right, right_lock, axis):
    a, fa, ta = _load(left, left_lock)
    b, fb, tb = _load(right, right_lock)
    require(
        ta == tb and a["inputs"]["gold"] == b["inputs"]["gold"],
        "unpaired gold or questions",
    )
    require(fa["title_first"] == fb["title_first"], "different title policies")
    ra, rb = fa["rule"], fb["rule"]
    if axis == "evaluation":
        require(
            ra != rb and a["inputs"] == b["inputs"],
            "evaluation needs the same exports and inventories with different rules",
        )
    else:
        require(axis == "generation" and ra == rb, "generation needs one fixed rule")
    pairs = {}
    for q in sorted(ta):
        x = a["scores"][ra]["per_question"][q]
        y = b["scores"][rb]["per_question"][q]
        pairs[q] = dict(
            left=x["mean"],
            right=y["mean"],
            delta={k: y["mean"][k] - x["mean"][k] for k in METRICS},
            reader_spreads=[x["spread_GNF1"], y["spread_GNF1"]],
        )
    return dict(
        axis=axis,
        locks=[left_lock, right_lock],
        rules=[ra, rb],
        vote_receipts=[a["receipts"], b["receipts"]],
        per_question=pairs,
        mean_right_minus_left={
            k: mean(x["delta"][k] for x in pairs.values()) for k in METRICS
        },
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("axis", choices=["generation", "evaluation"])
    p.add_argument("--left", required=True, type=Path)
    p.add_argument("--right", required=True, type=Path)
    p.add_argument("--left-lock", required=True)
    p.add_argument("--right-lock", required=True)
    print(json.dumps(paired(**vars(p.parse_args())), indent=2, ensure_ascii=False))
