"""Immutable D1-Q source audit and independent response/target oracle. Never sent to a reader."""

from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from itertools import product
from collections import Counter
from medharness import benchmark_metrics as b, benchmark_directional as d, export
from scripts import directional_eval as ev
from scripts.benchmark_registry import ROOT, encode, file_hash, check

H = ROOT / "data/assessment/D1Q"
PROTO = "f684d085bd9a95a41d4e3993c8f837bff697e686c98fe4c2a2e04b22d232b240"
SOURCE = "a98c53dbfd7d72409f907bc05c31b906488a6cfc0e9d8c59cff23264356f8b17"
AUDIT = "9c0542e44a5990114b8248557dd459c90149d87b815b1a282027e20348e6d94a"
AUTHOR = ROOT.parent / "d1-oracle-97478af1/cases.jsonl"


def verify_source():
    info = b._read_lock(H / "source.lock")
    room = Path(info["room"])
    key = info["cross"]
    check(
        info["sha256"] == SOURCE
        and info["protocol"] == PROTO == file_hash(ROOT / "docs/benchmark/D1-qualification.md"),
        "protocol changed",
    )
    check(
        file_hash(AUTHOR) == info["author"]
        and file_hash(room / "items.jsonl") == info["inputs"]
        and file_hash(room / "review.jsonl") == AUDIT,
        "source changed",
    )
    rows = list(b._rows(AUTHOR.read_bytes()))
    byid = {x["qid"]: x for x in rows}
    audit = list(b._rows((room / "review.jsonl").read_bytes()))
    check(
        len(byid) == len(audit) == len(rows) == len(key) == 18
        and set(key.values()) == byid.keys()
        and {u["uid"] for u in audit} == key.keys(),
        "incomplete audit",
    )
    check(all(v == 3 for v in Counter(x["family"] for x in rows).values()), "families")
    for r in b._rows((room / "items.jsonl").read_bytes()):
        original = byid[key[r["uid"]]]
        check(
            {k: r[k] for k in r if k != "uid"}
            == {k: original[k] for k in ("docs", "sentences", "facts", "conflicts")},
            "nonblind or incorrect source",
        )
    notes = []
    for review in audit:
        x = byid[key[review["uid"]]]
        q = x["qid"]
        check(
            not review["issues"] and x["events"] == review["events"] and x["recall"] == review["recall"],
            "unresolved audit " + q,
        )
        for i, (u, v) in enumerate(zip(x["units"], review["units"], strict=True), 1):
            a = x["sentences"][u["sentence"] - 1]["text"]
            check(all(a.count(z["focus"]) == 1 for z in (u, v)), "focus")
            check(
                all(u[k] == v[k] for k in ("s", "p", "dup", "sentence"))
                and (u["s"] and u["label"]) == (v["s"] and v["label"]),
                "audit conflict " + q,
            )
            if u["label"] != v["label"]:
                notes.append([q, i])
            if u["dup"]:
                check(
                    0 < u["dup"] < i
                    and not x["units"][u["dup"] - 1]["dup"]
                    and u["p"] == x["units"][u["dup"] - 1]["p"],
                    "duplicate semantics",
                )
            check(all(type(u[k]) is bool for k in ("p", "s", "label")), "nonboolean")
        check(2 <= len(x["facts"]) <= 3 and len(x["facts"]) == len(x["recall"]), "target denominator")
        check(
            all(
                (z["facts"], z["conflicts"], z["question"])
                == (x["facts"], x["conflicts"], x["question"])
                for z in rows
                if z["family"] == x["family"]
            ),
            "reference drift",
        )
    check(sorted(notes) == [["s03", 1], ["s18", 1], ["s18", 2]], "unreviewed difference")
    return rows, notes


def truth(x, mask=None):
    us = x["units"]
    good = {u["dup"] or i for i, u in enumerate(us, 1) if (mask[i - 1] if mask is not None else u["s"])}
    pay = [i for i, u in enumerate(us, 1) if u["p"] and not u["dup"] and i in good]
    hit = ["n" + str(i) for i, gs in enumerate(x["recall"], 1) if any(set(g) <= good for g in gs)]
    p = Fraction(len(pay), len(us))
    r = Fraction(len(hit), len(x["facts"]))
    return dict(
        pay=pay, hit=hit, p=float(p), r=float(r), f=float(2 * p * r / (p + r)) if p and r else 0.0
    )


def validate(x):
    us = x["units"]
    case = dict(
        facts=[dict(id="n" + str(i), kind="nuggets") for i in range(1, len(x["facts"]) + 1)],
        conflicts=[],
    )
    precision = dict(
        claims=[
            dict(
                claim=i,
                groups=[[1]] if u["p"] else [],
                reason="binary reverse input for counter check only",
            )
            for i, u in enumerate(us, 1)
            if not u["dup"]
        ]
    )
    recall = dict(
        facts=[
            dict(
                target=i,
                groups=[dict(claims=g, minimal=True, same_study=True, all_qualifiers=True) for g in gs],
                reason="fixed forward input",
            )
            for i, gs in enumerate(x["recall"], 1)
        ],
        conflicts=[],
    )
    for mask in product((True, False), repeat=len(us)):
        i1 = dict(
            claims=[
                dict(id=i, duplicate_of=u["dup"], supported=mask[i - 1]) for i, u in enumerate(us, 1)
            ],
            events=[],
        )
        c = d.count(case, i1, precision, recall)
        want = truth(x, mask)
        check(
            [v["claim"] for v in c["precision_credit"]] == want["pay"]
            and set(c["covered_by"]) == set(want["hit"])
            and abs(b._metrics(c["counts"])["gnf1"] - want["f"]) < 1e-12,
            "counter vs source",
        )
    return 2 ** len(us)


def render(x):
    docs = {
        str(i): dict(pmid=str(7000000 + i), year=doc["year"], title=doc["title"])
        for i, doc in enumerate(x["docs"], 1)
    }
    spans = {str(i): dict(key=str(i), text=t["excerpt"]) for i, t in enumerate(x["docs"], 1)}
    answer = [dict(text=v["text"], spans=list(map(str, v["refs"]))) for v in x["sentences"]]
    uid = b._digest(["D1-Q", x["qid"]])
    state = SimpleNamespace(qid=uid, question=x["question"], answer=answer, docs=docs, spans=spans)
    a = export.render(state, "blind", "blind")
    bound = {
        j: docs[k] for j, k in enumerate(dict.fromkeys(s for row in answer for s in row["spans"]), 1)
    }
    labels = {str(i): doc for i, doc in bound.items()}

    def refs(prefix, items):
        return [dict(id=f"{prefix}{i}", text=t) for i, t in enumerate(items, 1)]

    g = dict(
        qid=uid,
        question=x["question"],
        nuggets=refs("n", x["facts"]),
        conflicts=refs("c", x["conflicts"]),
        cca="positive" if x["conflicts"] else "negative",
        source_docs=labels,
    )
    data = ev.project(a, x["question"], labels)
    for u, v in zip(data["sentences"], x["sentences"], strict=True):
        check(
            u["text"] == v["text"]
            and [data["excerpts"][i - 1]["text"] for i in u["refs"]]
            == [x["docs"][j - 1]["excerpt"] for j in v["refs"]],
            "citation drift",
        )
    return a, g


def inputs():
    rows, notes = verify_source()
    answers = []
    gold = []
    families = {}
    cross = {}
    pairs = []
    masks = 0
    byid = {x["qid"]: x for x in rows}
    for x in rows:
        masks += validate(x)
        a, g = render(x)
        uid = g["qid"]
        answers.append(a)
        gold.append(g)
        cross[uid] = x["qid"]
        families[uid] = x["family"]
        for k in x["better_than"]:
            check(
                x["family"] == byid[k]["family"] and truth(x)["f"] > truth(byid[k])["f"], "ordered pair"
            )
            pairs.append([x["qid"], k])
    check(len(pairs) == len(set(map(tuple, pairs))) >= 12, "not enough distinct ordered pairs")
    return (
        encode(answers),
        encode(gold),
        dict(
            protocol=PROTO,
            source=SOURCE,
            audit=AUDIT,
            notes=notes,
            pairs=pairs,
            masks=masks,
            cross=cross,
            families=families,
            impl=file_hash(Path(__file__)),
            scorer=ev.protocol(),
        ),
    )


def stage():
    import os

    os.umask(0o077)
    answers, gold, meta = inputs()
    b._publish(H / "answers.jsonl", answers)
    b._publish(H / "gold.jsonl", gold)
    study = b._seal(H / "study.lock", dict(**meta, answers=b._sha(answers), gold=b._sha(gold)))
    print("study", study["sha256"], "masks", meta["masks"], "orders", len(meta["pairs"]))
    for rep in ("first", "second"):
        m = ev.prepare(H / "answers.jsonl", H / "gold.jsonl", H / rep, "D1Q-high-" + rep)
        print(rep, m["sha256"], len(m["mapping"]))


if __name__ == "__main__":
    stage()
