"""D1-Q: verify both administrations against the locked binary truth. No grading from legacy votes."""

from pathlib import Path
import os
from statistics import mean
from collections import Counter
from scripts import d1_admin as admin, d1_source as src, directional_eval as ev
from scripts.benchmark_registry import check, file_hash
from medharness import benchmark_metrics as b

STUDY = "5347c8f4428d42823d7618e7fb0fa776905112e70ad164e4425ac07f03f255b0"
REPS = ("first", "second")
PINS = (
    "12bdc125e2336e5185070c4695478cb89a946580ce5f71e78b6c8296b514ae04",
    "80938cdc43cbe7738e7d912f80c0dc5f018c00f9616ed1cd7c6c53076b5a91b9",
)
FORBIDDEN = {
    "84196b33-4e22-4701-bc90-5e49ed5be365",
    "a89f36d1-24ee-4b20-a296-474d7c7fc7ca",
    "778e199a-13c0-4d9d-8280-92fd7f7a8d0e",
    "61d16461-c4f7-4e43-ad2e-55888aca63e7",
    "da439651-d55f-485c-912f-82b1ac7f25e9",
}


def bind(home, study, pins):
    check(admin.lock(home, "study")["sha256"] == study, "unrecognized source")
    check(len(pins) == 2, "need two complete repetitions")
    readers = []
    for rep, (units, votes) in zip(REPS, pins, strict=True):
        h = home / rep
        for phase, pin in [("units", units), ("votes", votes)]:
            readers.extend(admin.replay(h, phase, pin))
    check(len(readers) == len(set(readers)) and not set(readers) & FORBIDDEN, "reader reused")
    return readers


def diagnostics(h):
    f = admin.lock(h, "freeze")
    m = admin.lock(h, "manifest")
    inventory = {k: f["units"][ids["units"]] for k, ids in m["mapping"].items()}
    pools = ev._replay(h, f, m["cases"], inventory)
    votes = {k: b._ingest(h / (k + ".votes.jsonl"), pool) for k, pool in pools.items()}
    issues = {}
    obs = {}
    for case in m["cases"]:
        uid = case["qid"]
        u = inventory.get(uid)
        views = {k: votes[k][v] for k, v in f["mapping"].get(uid, {}).items()}
        try:
            out = ev._evaluate(case, u, views)
        except (ValueError, KeyError, TypeError) as e:
            issues[uid] = dict(why=str(e), flags={k: v["flags"] for k, v in views.items()})
            continue
        obs[uid] = dict(units=u, views=views, result=out)
    return obs, issues


def score(h, obs):
    pin = admin.lock(h, "freeze")["sha256"]
    paths = [h / (k + ".votes.jsonl") for k in ev.TASKS]
    if (h / "directional.lock").exists():
        r = admin.lock(h, "directional")
    else:
        r = ev.score(h, pin, *paths)
    check(
        r["freeze"] == pin
        and r["protocol"] == ev.protocol()
        and r["per_question"] == [item["result"] for item in obs.values()]
        and r["n"] == len(obs)
        and not r["admissible"],
        "export replay",
    )
    for k in ev.TASKS:
        check(
            {
                row["request_id"]: row["judgment"]
                for row in b._rows((h / (k + ".votes.jsonl")).read_bytes())
            }
            == r["votes"][k],
            "vote drift",
        )
    return r["sha256"]


def binary(pred, actual):
    tp = len(pred & actual)
    fp = len(pred - actual)
    fn = len(actual - pred)
    return dict(
        tp=tp,
        fp=fp,
        fn=fn,
        p=tp / len(pred) if pred else 0,
        r=tp / len(actual) if actual else 0,
        extra=sorted(pred - actual),
        missed=sorted(actual - pred),
    )


def compare(x, obs):
    u = obs["units"]
    c = u["claims"]
    votes = obs["views"]
    row = obs["result"]["full"]
    expect = src.truth(x)
    pred = row["metrics"]
    units = x["units"]
    alignment = []
    for i, (raw, unit) in enumerate(zip(c, units), 1):
        if raw["sentence"] != unit["sentence"] or raw["duplicate_of"] != unit["dup"]:
            alignment.append(i)
            continue
        text = x["sentences"][unit["sentence"] - 1]["text"]
        a = text.index(raw["quote"])
        b0 = text.index(unit["focus"])
        if max(a, b0) >= min(a + len(raw["quote"]), b0 + len(unit["focus"])):
            alignment.append(i)
    if len(c) != len(units):
        alignment.append("different unit counts")
    prompts = {i for i, v in enumerate(units, 1) if v["p"] and not v["dup"]}
    out = dict(
        denominator=[len(c), len(units)],
        alignment=alignment,
        grounded=binary(set(row["covered_by"]), set(expect["hit"])),
        credit=binary({z["claim"] for z in row["precision_credit"]}, set(expect["pay"])),
        support=binary(
            {z["claim"] for z in votes["support"]["claims"] if z["supported"]},
            {i for i, v in enumerate(units, 1) if v["s"]},
        ),
        reverse=binary({z["claim"] for z in votes["precision"]["claims"] if z["groups"]}, prompts),
        labels=binary(
            set(obs["result"]["label_dependent"]),
            {i for i, v in enumerate(units, 1) if v["s"] and v["label"]},
        ),
        conflict=[row["counts"][k] for k in ("tp", "fp", "fn")],
        expected_conflict=[
            sum(bool(i) for i in x["events"]),
            x["events"].count(0),
            len(x["conflicts"]) - sum(bool(i) for i in x["events"]),
        ],
        events=row["conflicts_by"],
        event_truth={"c" + str(t): i for i, t in enumerate(x["events"], 1) if t},
        observed=[pred["gnp"], pred["gnr"], pred["gnf1"]],
        expected=[expect["p"], expect["r"], expect["f"]],
        hit=sorted(row["covered_by"]),
        delta=pred["gnf1"] - expect["f"],
    )
    return out


def summarize(detail, pairs):
    mistakes = {}
    metrics = {}
    for k in ("grounded", "credit", "reverse", "support", "labels"):
        c = Counter({j: sum(v[k][j] for v in detail.values()) for j in ("tp", "fp", "fn")})
        metrics[k] = dict(
            c, p=c["tp"] / max(1, c["tp"] + c["fp"]), r=c["tp"] / max(1, c["tp"] + c["fn"])
        )
    for q, v in detail.items():
        errors = [k for k in metrics if v[k]["fp"] or v[k]["fn"]]
        if v["alignment"]:
            errors.append("units")
        if v["conflict"] != v["expected_conflict"] or v["events"] != v["event_truth"]:
            errors.append("events")
        if errors:
            mistakes[q] = errors
    order = Counter()
    for i, j in pairs:
        diff = detail[i]["observed"][2] - detail[j]["observed"][2]
        order["better" if diff > 1e-12 else "tie" if diff >= -1e-12 else "reversed"] += 1
    mae = mean(abs(v["delta"]) for v in detail.values())
    signed = mean(v["delta"] for v in detail.values())
    numeric = (
        all(
            metrics[k]["fp"] == 0 and min(metrics[k]["p"], metrics[k]["r"]) >= 0.95
            for k in ("grounded", "credit")
        )
        and mae <= 0.05
        and order["reversed"] == 0
    )
    return dict(
        metrics=metrics, mae=mae, signed=signed, ordering=dict(order), numeric=numeric, review=mistakes
    )


def screen(pins):
    os.umask(0o077)
    h = src.H
    study = admin.lock(h, "study")
    a, g, config = src.inputs()
    rows, _ = src.verify_source()
    byid = {r["qid"]: r for r in rows}
    check(
        study["sha256"] == STUDY
        and study == dict(config, answers=b._sha(a), gold=b._sha(g), sha256=STUDY)
        and a == (h / "answers.jsonl").read_bytes()
        and g == (h / "gold.jsonl").read_bytes(),
        "source drift",
    )
    for rep, pin in zip(REPS, PINS, strict=True):
        check(admin.lock(h / rep, "units.rooms")["sha256"] == pin, "unapproved rooms")
    readers = bind(h, STUDY, pins)
    result = dict(
        study=STUDY,
        pins=pins,
        readers=readers,
        impl=file_hash(Path(__file__)),
        scorer=ev.protocol(),
        passes=[],
        admissible=False,
    )
    tested = [diagnostics(h / t) for t in REPS]
    if any(issues for _, issues in tested):
        result.update(issues=[issues for _, issues in tested], may_transfer=False)
        return result
    for t, (obs, _) in zip(REPS, tested, strict=True):
        proof = score(h / t, obs)
        detail = {k: compare(byid[k], obs[u]) for u, k in config["cross"].items()}
        result["passes"].append(
            dict(lock=proof, detail=detail, summary=summarize(detail, config["pairs"]))
        )
    one, two = result["passes"]
    x, y = one["detail"], two["detail"]
    n = sum(len(r["facts"]) for r in rows)
    changes = sum(len(set(x[q]["hit"]) ^ set(y[q]["hit"])) for q in x)
    difference = mean(abs(x[q]["delta"] - y[q]["delta"]) for q in x)
    result["repeat"] = dict(same=n - changes, total=n, mae=difference)
    numeric = (
        changes <= 0.05 * n and difference <= 0.05 and all(v["summary"]["numeric"] for v in (one, two))
    )
    result.update(
        numeric=numeric, may_transfer=numeric and not any(v["summary"]["review"] for v in (one, two))
    )
    return result


def save(pins):
    result = screen(pins)
    receipt = b._seal(src.H / "screen.lock", result)
    print(
        b._json(
            {
                k: v
                for k, v in receipt.items()
                if k not in ("pins", "readers", "passes", "scorer", "impl")
            }
        )
    )
    print("Readers", len(receipt["readers"]))
    for p in receipt["passes"]:
        print(b._json(p["summary"]))
