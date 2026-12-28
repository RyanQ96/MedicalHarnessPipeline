"""Paired sensitivity or generation contrast from two locked, complete runs."""

import argparse
import json
from pathlib import Path
from statistics import mean

from spark2.e1 import (
    METRICS,
    decode,
    encode,
    read,
    read_votes,
    require,
    score,
    sha,
    unpack,
)


def binding(packet_sha, vote_sha):
    return sha(encode(["paired-v1", packet_sha, vote_sha]))


def seal(packet, votes, out):
    """Reader closeout before handoff, using only the assigned files."""
    prompt = read(packet)
    data = read(votes)
    read_votes(prompt, data)
    digest = binding(sha(prompt), sha(data))
    with out.open("x", encoding="utf-8") as f:
        print(digest, file=f)
    return digest


def _load(folder, lock):
    result = score(folder, lock)
    manifest = read(folder / "manifest.json")
    require(sha(manifest) == lock, "manifest changed")
    file = decode(manifest)
    for reader, vote_sha in result["receipts"].items():
        expected = binding(file["readers"][reader]["sha256"], vote_sha)
        require(
            read(folder / f"{reader}.seal") == expected + "\n",
            f"{reader} receipt mismatch",
        )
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
    sub = p.add_subparsers(dest="axis", required=True)
    receipt = sub.add_parser("seal")
    for flag in ("packet", "votes", "out"):
        receipt.add_argument("--" + flag, required=True, type=Path)
    for axis in ("generation", "evaluation"):
        cmd = sub.add_parser(axis)
        cmd.add_argument("--left", required=True, type=Path)
        cmd.add_argument("--right", required=True, type=Path)
        cmd.add_argument("--left-lock", required=True)
        cmd.add_argument("--right-lock", required=True)
    args = p.parse_args()
    if args.axis == "seal":
        print(seal(args.packet, args.votes, args.out))
    else:
        print(json.dumps(paired(**vars(args)), indent=2, ensure_ascii=False))
