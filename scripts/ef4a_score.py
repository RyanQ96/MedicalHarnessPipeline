"""Offline split and evaluation of the fixed EF4A question triplets."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

CHALLENGE_SHA256 = "783db810d1d5c4af49e0117dcfe5bc7693a7e6afff6f451540f6bbc98a3ab771"
INPUT = ("id", "question", "result", "context")
LABEL = ("id", "group", "focus", "expected", "category", "rationale")
TARGET = {"correct": "MATCH", "near": "MISMATCH", "missing": "UNKNOWN"}
ARMS = ("A", "B", "C")


def digest(data):
    return sha256(data).hexdigest()


def unique_object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("Duplicate field in JSON record")
    return obj


def records(data):
    """Case identity must be unique even when the caller does not preserve order."""
    rows = {}
    for line in data.splitlines():
        row = json.loads(line, object_pairs_hook=unique_object)
        key = row.get("id") if isinstance(row, dict) else None
        if not isinstance(key, str) or not key.strip() or key in rows:
            raise ValueError("Missing or duplicate case ID")
        rows[key] = row
    return rows


def split(data):
    if digest(data) != CHALLENGE_SHA256:
        raise ValueError("Unexpected EF4A challenge digest")
    rows = records(data)
    groups = defaultdict(list)
    for r in rows.values():
        if set(r) != set(INPUT + LABEL) or r["expected"] != TARGET.get(r["category"]):
            raise ValueError("Invalid challenge record")
        groups[r["group"]].append(r)
    if len(groups) != 12 or len({r["question"] for r in rows.values()}) != len(groups):
        raise ValueError("Expected 12 distinct questions")
    for group in groups.values():
        if (len(group) != 3 or {r["category"] for r in group} != set(TARGET)
                or len({(r["question"], r["focus"]) for r in group}) != 1):
            raise ValueError("Invalid triplet")

    def encode(name, fields):
        # Opaque IDs were assigned independently of categories. Separate permutations
        # prevent a downstream join by row number and keep generation label-free.
        order = sorted(rows, key=lambda key: digest(f"ef4a/{name}/{key}".encode()))
        return b"".join((json.dumps({k: rows[i][k] for k in fields}, ensure_ascii=False)
                         + "\n").encode() for i in order)

    return {"inputs.jsonl": encode("input", INPUT), "labels.jsonl": encode("label", LABEL)}


def write_checked(directory, files, check=False):
    """Refuse to replace archived data. Allow an identical rerun or a read-only check."""
    for name, payload in files.items():
        path = directory / name
        if (check or path.exists()) and (not path.is_file() or path.read_bytes() != payload):
            raise ValueError(f"Missing or changed file {path}")
    if check:
        return
    directory.mkdir(parents=True, exist_ok=True)
    for name, payload in files.items():
        path = directory / name
        if not path.exists():
            with path.open("xb") as f:
                path.chmod(0o600)
                f.write(payload)
        if path.read_bytes() != payload:
            raise ValueError(f"Failed to verify {path}")


def prepare(root, check=False):
    files = split((root / "challenge.jsonl").read_bytes())
    write_checked(root, files, check)
    return {k: digest(v) for k, v in files.items()}


def validate_arm(a):
    if (not isinstance(a, dict) or a.get("state") not in TARGET.values()
            or type(a.get("any")) is not bool
            or any(type(a.get(k)) is not int or a[k] < 0 for k in ("tokens", "errors"))):
        raise ValueError("Invalid arm output")
    return {k: a[k] for k in ("state", "tokens", "any", "errors")}


def join(labels, pairs):
    if labels.keys() != pairs.keys():
        raise ValueError("Case IDs differ from the sealed panel")
    rows = []
    for key, label in labels.items():
        arms = pairs[key].get("arms")
        if not isinstance(arms, dict) or set(arms) != set(ARMS):
            raise ValueError("Expected exactly arms A, B and C")
        rows.append(dict(label, arms={k: validate_arm(arms[k]) for k in ARMS}))
    return rows


def ratio(count, total):
    return dict(count=count, total=total, rate=count / total if total else None)


def metrics(rows, arm):
    table = Counter()
    links = Counter()
    tokens = errors = invalid_cases = 0
    for r in rows:
        a = r["arms"][arm]
        table[r["expected"], a["state"]] += 1
        links[r["expected"]] += int(a["any"])
        tokens += a["tokens"]
        errors += a["errors"]
        invalid_cases += int(a["errors"] > 0)
    matrix = {y: {z: table[y, z] for z in TARGET.values()} for y in TARGET.values()}
    n = {y: sum(v.values()) for y, v in matrix.items()}

    def closure(tp, wrong, missing):
        return dict(recall=ratio(tp, n["MATCH"]),
                    false_closure=ratio(wrong + missing, n["MISMATCH"] + n["UNKNOWN"]),
                    wrong_binding=ratio(wrong, n["MISMATCH"]),
                    missing_closure=ratio(missing, n["UNKNOWN"]))

    result = closure(*(matrix[y]["MATCH"] for y in TARGET.values()))
    result.update(mismatch_detection=ratio(matrix["MISMATCH"]["MISMATCH"], n["MISMATCH"]),
                  unknown=ratio(sum(row["UNKNOWN"] for row in matrix.values()), len(rows)),
                  unknown_on_missing=ratio(matrix["UNKNOWN"]["UNKNOWN"], n["UNKNOWN"]),
                  any_link=closure(*(links[y] for y in TARGET.values())), confusion=matrix,
                  errors=errors, invalid_cases=invalid_cases, tokens=tokens,
                  tokens_per_case=tokens / len(rows))
    return result


def summarize(rows):
    arms = {a: metrics(rows, a) for a in ARMS}
    for values in arms.values():
        # The retired probes and leakage audit are separate requirements for promotion.
        values["synthetic_gate_passed"] = (values["false_closure"]["count"] == 0
                                           and values["recall"]["count"] >= 10
                                           and values["mismatch_detection"]["count"] >= 9)
    by_focus = {}
    for focus in sorted({r["focus"] for r in rows}):
        panel = [r for r in rows if r["focus"] == focus]
        by_focus[focus] = {a: metrics(panel, a) for a in ARMS}
    return dict(cases=len(rows), groups=len({r["group"] for r in rows}), arms=arms, by_focus=by_focus)


def score(root, out, check=False):
    hashes = prepare(root, check=True)
    raw = (root / "run/pairs.jsonl").read_bytes()
    labels = records((root / "labels.jsonl").read_bytes())
    rows = join(labels, records(raw))
    summary = summarize(rows)
    summary["hashes"] = {"challenge.jsonl": CHALLENGE_SHA256, **hashes, "run/pairs.jsonl": digest(raw)}
    files = {name: (json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
             for name, obj in (("summary.json", summary), ("results.json", rows))}
    write_checked(out, files, check)
    return summary["arms"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for name in ("prepare", "score"):
        stage = sub.add_parser(name)
        stage.add_argument("--root", type=Path, required=True)
        stage.add_argument("--check", action="store_true")
        if name == "score":
            stage.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    result = (prepare(args.root, args.check) if args.action == "prepare"
              else score(args.root, args.out, args.check))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
