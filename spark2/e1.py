"""Offline, deterministic aggregation of independent common-inventory readings.

No model calls. Never loads a default question bank, export, reference or vote.
Public commands: inventory, prepare, check, score. See docs/v2/results/e1_cross28.
"""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

from .e1_export import build
from .e1_rubrics import RULES, prompt

METRICS = ("SNP", "SNR", "E", "GNP", "GNR", "GNF1")
DIVIDER = "\n\nITEMS (one JSON object per line)\n"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _unique(pairs):
    require(len(pairs) == len(dict(pairs)), "duplicate key")
    return dict(pairs)


def decode(data):
    return json.loads(
        data,
        object_pairs_hook=_unique,
        parse_constant=lambda token: require(False, f"invalid constant {token}"),
    )


def encode(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    )


def lines(data):
    return [decode(x) for x in data.split("\n") if x.strip()]


def sha(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def nonempty(text):
    return isinstance(text, str) and text.strip()


def array(a, n=None):
    require(
        type(a) is list and (n is None or len(a) == n), f"expected array length {n}"
    )
    return a


def inventory(answers):
    """Target- and evidence-blind worksheet. Fill in distinct claims and skips."""
    sheet = {}
    for row in answers:
        meta = row["metadata"]
        key = str(meta["info_need_id"])
        require(key not in sheet, "duplicate answer")
        texts = [s[f"sentence{i}"]["text"] for i, s in enumerate(row["sentences"], 1)]
        sheet[key] = dict(
            question=meta["info_need"], sentences=texts, units=[], skips=[]
        )
    require(sheet, "empty inventory")
    return sheet


def validate_item(item):
    sents = array(item["sentences"])
    facts = item["facts"]
    refs = item["references"]
    require(
        nonempty(item["question"]) and facts and refs,
        "empty question, facts or references",
    )
    require(all(nonempty(k) and nonempty(v) for k, v in facts.items()), "bad fact")
    require(all(nonempty(v) for v in array(item["conflicts"])), "bad conflict")
    for k, ref in refs.items():
        require(
            nonempty(k)
            and nonempty(ref["excerpt"])
            and all(type(ref[f]) is str for f in ("label", "title")),
            "bad reference",
        )
    for s in sents:
        links = array(s["refs"])
        require(
            nonempty(s["text"])
            and links
            and len(links) == len(set(links))
            and set(links) <= refs.keys(),
            "bad sentence or citation links",
        )
    seen = set()
    indices = set(range(1, len(sents) + 1))
    prev = 0
    require(array(item["units"]), "empty unit inventory")
    for u in item["units"]:
        i, q = array(u, 2)
        require(type(i) is int and i in indices and i >= prev, "bad sentence order")
        prev = i
        t = sents[i - 1]["text"]
        require(
            nonempty(q) and q in t and t.find(q) == t.rfind(q) and (i, q) not in seen,
            "absent, ambiguous or duplicate focus",
        )
        seen.add((i, q))
    covered = {i for i, _ in seen}
    for skip in array(item.get("skips", [])):
        i, reason = array(skip, 2)
        require(
            type(i) is int and i in indices - covered and nonempty(reason), "bad skip"
        )
        covered.add(i)
    require(covered == indices, "unaccounted sentence")


def make_packet(rule, items):
    for x in items:
        validate_item(x)
    require(
        items and len({x["id"] for x in items}) == len(items),
        "empty or duplicate items",
    )
    return prompt(rule) + DIVIDER + "".join(encode(x) + "\n" for x in items)


def unpack(packet):
    instructions, sep, data = packet.partition(DIVIDER)
    match = [r for r in RULES if instructions == prompt(r)]
    require(sep and len(match) == 1, "unknown or modified instructions")
    items = lines(data)
    require(make_packet(match[0], items) == packet, "noncanonical packet")
    return match[0], items


def _indices(ids, allowed):
    require(
        all(type(i) is int and i in allowed for i in array(ids))
        and len(ids) == len(set(ids)),
        "invalid or duplicate unit",
    )
    return set(ids)


def _validate(item, row, rule):
    expected = {"id", "P", "R", "E", "C", "X", "note"}
    if rule == "judge3":
        expected.update("STB")
    require(type(row) is dict and row.keys() == expected, "vote fields")
    require(
        row["id"] == item["id"] and nonempty(row["note"]),
        "ID/order mismatch or empty note",
    )
    n = len(item["units"])
    ids = set(range(1, n + 1))
    for p in array(row["P"], n):
        require(
            all(nonempty(f) and f in item["facts"] for f in array(p))
            and len(p) == len(set(p)),
            "unknown or repeated fact",
        )
    require(
        type(row["R"]) is dict and row["R"].keys() == item["facts"].keys(), "R keys"
    )
    for groups in row["R"].values():
        seen = []
        for group in array(groups):
            got = _indices(group, ids)
            require(
                got and not any(s <= got or got <= s for s in seen),
                "empty or redundant R proof",
            )
            seen.append(got)
    for (i, _), evidence in zip(item["units"], array(row["E"], n), strict=True):
        require(type(evidence) is dict, "E needs one witness map per unit")
        for ref, q in evidence.items():
            require(ref in item["sentences"][i - 1]["refs"], "uncited witness")
            require(
                nonempty(q) and q in item["references"][ref]["excerpt"],
                f"absent witness in ref {ref}: {q!r}",
            )
    events = array(row["C"], len(item["conflicts"]))
    require(all(type(i) is int and i in ids | {0} for i in events), "invalid event")
    _indices([i for i in events if i] + array(row["X"]), ids)
    if rule == "judge3":
        for key in "STB":
            require(
                all(type(b) is int and b in (0, 1) for b in array(row[key], n)),
                "invalid flags",
            )
        for b, t, e in zip(row["B"], row["T"], row["E"], strict=True):
            require(b <= t <= bool(e), "inconsistent support tiers")


def read_votes(packet, data):
    rule, items = unpack(packet)
    rows = lines(data)
    require(len(rows) == len(items), "missing or extra vote")
    for i, (item, row) in enumerate(zip(items, rows, strict=True), 1):
        try:
            _validate(item, row, rule)
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"row {i}: {exc}") from exc
    return rule, items, rows


def verdict(item, row, mode):
    """Independent semantic flags plus mechanically grounded precision/coverage."""
    e = list(map(bool, row["E"]))
    p = list(map(bool, row["P"]))
    if mode in {"excerpt", "strict"}:
        e = list(map(bool, row["T" if mode == "excerpt" else "B"]))
    if mode == "strict":
        p = list(map(bool, row["S"]))
    proofs = [row["R"][f] for f in item["facts"]]
    r = list(map(bool, proofs))
    gp = [a and b for a, b in zip(p, e, strict=True)]
    gr = [any(all(e[i - 1] for i in g) for g in groups) for groups in proofs]
    return dict(
        P=p, R=r, E=e, C=list(map(bool, row["C"])), X=len(row["X"]), GP=gp, GR=gr
    )


def metrics(v):
    p, r = mean(v["GP"]), mean(v["GR"])
    return dict(
        SNP=mean(v["P"]),
        SNR=mean(v["R"]),
        E=mean(v["E"]),
        GNP=p,
        GNR=r,
        GNF1=2 * p * r / (p + r) if p + r else 0.0,
        events_found=sum(v["C"]),
        events_required=len(v["C"]),
        spurious=v["X"],
        claims=len(v["P"]),
        facts=len(v["R"]),
    )


def summaries(paired):
    """First compute independent scores, then mean readers, then mean questions."""
    questions = {}
    for key, (a, b) in sorted(paired.items()):
        views = [metrics(a), metrics(b)]
        questions[key] = dict(
            readers=views,
            mean={k: mean(x[k] for x in views) for k in METRICS},
            spread_GNF1=abs(views[0]["GNF1"] - views[1]["GNF1"]),
            disagreements={
                k: sum(i != j for i, j in zip(a[k], b[k], strict=True))
                for k in ("P", "R", "E", "C", "GP", "GR")
            },
        )
    return dict(
        per_question=questions,
        macro={k: mean(q["mean"][k] for q in questions.values()) for k in METRICS},
    )


def prepare(answers, gold, sheet, title_first, rule, folder):
    blind = inventory(answers)
    pairs = build(answers, gold, title_first=title_first)
    require(sheet.keys() == pairs.keys(), "inventory keys")
    for qid, x in pairs.items():
        u = sheet[qid]
        require(
            u.keys() == blind[qid].keys()
            and all(u[k] == blind[qid][k] for k in ("question", "sentences")),
            "stale inventory",
        )
        x.update(units=u["units"], skips=u["skips"])
        validate_item(x)
    manifest = dict(
        version=1,
        rule=rule,
        title_first=title_first,
        readers={},
        inputs={
            k: sha(encode(value))
            for k, value in dict(answers=answers, gold=gold, inventory=sheet).items()
        },
    )
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for r in ("r1", "r2"):
        mapping = {sha(encode([r, x]))[:16]: qid for qid, x in pairs.items()}
        require(len(mapping) == len(pairs), "identical anonymous items")
        packet = make_packet(
            rule, [dict(id=i, **pairs[mapping[i]]) for i in sorted(mapping)]
        )
        (folder / f"{r}.txt").write_text(packet, encoding="utf-8")
        manifest["readers"][r] = dict(mapping=mapping, sha256=sha(packet))
    lock = encode(manifest) + "\n"
    (folder / "manifest.json").write_text(lock, encoding="utf-8")
    return sha(lock)


def read(path):
    return path.read_bytes().decode("utf-8")


def score(folder, lock):
    raw = read(folder / "manifest.json")
    require(sha(raw) == lock, "manifest mismatch")
    manifest = decode(raw)
    rule = manifest["rule"]
    modes = [rule] + (["excerpt", "strict"] if rule == "judge3" else [])
    paired = {m: {} for m in modes}
    inputs = {}
    receipts = {}
    for r in ("r1", "r2"):
        record = manifest["readers"][r]
        packet = read(folder / f"{r}.txt")
        require(sha(packet) == record["sha256"], "packet mismatch")
        data = read(folder / f"{r}.jsonl")
        receipts[r] = sha(data)
        actual, items, rows = read_votes(packet, data)
        require(
            actual == rule and set(record["mapping"]) == {i["id"] for i in items},
            "bad reader",
        )
        for item, row in zip(items, rows, strict=True):
            qid = record["mapping"][item.pop("id")]
            require(inputs.setdefault(qid, item) == item, "different reader inputs")
            for m in modes:
                paired[m].setdefault(qid, []).append(verdict(item, row, m))
    return dict(
        lock=lock,
        inputs=manifest["inputs"],
        receipts=receipts,
        scores={m: summaries(paired[m]) for m in modes},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    inv = sub.add_parser("inventory")
    prep = sub.add_parser("prepare")
    for p in (inv, prep):
        p.add_argument("--answers", type=Path, required=True)
        p.add_argument("--out", type=Path, required=True)
    prep.add_argument("--gold", nargs="+", type=Path, required=True)
    prep.add_argument("--inventory", type=Path, required=True)
    prep.add_argument("--rubric", choices=RULES, default="e1")
    policy = prep.add_mutually_exclusive_group(required=True)
    policy.add_argument("--title-first", action="store_true")
    policy.add_argument("--body-only", action="store_true")
    check = sub.add_parser("check")
    check.add_argument("--packet", type=Path, required=True)
    check.add_argument("--votes", type=Path, required=True)
    agg = sub.add_parser("score")
    agg.add_argument("--run", type=Path, required=True)
    agg.add_argument("--lock", required=True)
    args = parser.parse_args()
    if args.action == "inventory":
        sheet = inventory(lines(read(args.answers)))
        with args.out.open("x", encoding="utf-8") as f:
            json.dump(sheet, f, ensure_ascii=False, indent=2)
    elif args.action == "prepare":
        print(
            prepare(
                lines(read(args.answers)),
                [x for p in args.gold for x in lines(read(p))],
                decode(read(args.inventory)),
                args.title_first,
                args.rubric,
                args.out,
            )
        )
    elif args.action == "check":
        _, _, rows = read_votes(read(args.packet), read(args.votes))
        print("valid rows", len(rows))
    else:
        print(json.dumps(score(args.run, args.lock), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
