"""Join the sealed lexical flags to STOP once. Read only the frozen inputs and judgments."""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.p4a_prepare import digest, save, ROOT, OUT

STOP = Path("docs/results/stop_audit")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def hashed(manifest):
    for line in manifest.read_text().splitlines():
        h, path = line.split()
        require(h == sha256(Path(path).read_bytes()).hexdigest(), path)


def read(p):
    return json.loads(p.read_bytes())


def review():
    labeled = {}
    for line in (OUT / "review.txt").read_text().splitlines():
        tag, result, note = line.split(" ", 2)
        require(tag not in labeled and result in ("complete", "partial", "wrong", "unsafe",
                                                  "redundant", "uncertain", "context"), tag)
        labeled[tag] = result, note
    return labeled


def join():
    for manifest in (OUT / "freeze.sha256", OUT / "outputs.sha256", STOP / "freeze.sha256"):
        hashed(manifest)
    inputs = read(ROOT / "inputs.json")
    lookup = read(ROOT / "lookup.json")
    pred = read(ROOT / "predictions.json")
    notes = review()
    require(inputs.keys() == lookup.keys() == pred.keys(), "key mismatch")
    by_id = {(p, q, j): tag for tag, links in lookup.items() for p, q, j in links}
    rows = []
    for q in read(STOP / "questions.json"):
        qid, k = q["qid"], q["panel"]
        for j, sentence in enumerate(q["answer"], 1):
            tag = by_id.pop((k, qid, j))
            x = inputs[tag]
            require(digest(x) == tag and x["sentence"] == sentence["text"] and x["question"] == q["question"], tag)
            r = pred[tag]
            require(r["broad"] == (j in q["exposure"]["broad"]), tag)
            hit = r["hit"]
            short = str(k) + qid[-2:] + chr(64 + j)
            status, note = notes.pop(short) if hit else ("silent", "")
            if hit:
                s, e = hit["sid"], hit["end"]
                require(s in sentence["spans"] and x["evidence"][s] == q["excerpts"][s], tag)
                require(x["evidence"][s][hit["start"]:e] == hit["span"], tag)
                require(x["question"][hit["question_start"]:hit["question_end"]] == hit["query"], tag)
            local = [m for m in q["misses"] if m.get("prompt") and m["anchor"] == j]
            direct = [m["id"] for m in local if m["prompt"] == "direct"]
            required = [t for t, ids in q["exposure"]["required_by_target"].items() if j in ids]
            if status in {"complete", "partial"}:
                require(direct and all(hit["sid"] in m["witnesses"] for m in local if m["id"] in direct), short)
            # The one multi-target anchor has exactly the same intended phrase for both.
            if len(direct) > 1:
                require(len({tuple(m["witnesses"]) for m in local if m["id"] in direct}) == 1, short)
            rows.append(dict(panel=k, qid=qid, sentence=j, **r, status=status, reason=note,
                             required=required, direct=direct, local=[m["id"] for m in local],
                             complete=direct if status == "complete" else [],
                             prop_count=len(x["proposals"]), key=tag))
    require(not notes and not by_id and len(rows) == 268, "unexpected coverage")
    return rows


def tally(subset, key):
    touched = defaultdict(set)
    for r in subset:
        if r[key]:
            touched[r["qid"]].add(r["sentence"])
    joint = set()
    for q in read(STOP / "questions.json"):
        idx = touched.get(q["qid"], set())
        if not idx:
            continue
        s = next(r["arms"]["STOP"] for r in read(Path(f'docs/results/p{q["panel"]}/readings.json'))
                 if r["qid"] == q["qid"])
        full = {j for j, v in enumerate(s["verdicts"], 1) if v["support"] == "full"}
        for target in q["earned"]:
            for reader in s["readers"].values():
                groups = [g for g in reader["groups"][int(target[-1])-1] if set(g) <= full]
                require(groups, target)
                if all(idx.intersection(g) for g in groups):
                    joint.add(target)
    chosen = [r for r in subset if r[key]]
    return dict(flags=len(chosen), questions=len(touched), local_positions=sum(bool(r["local"]) for r in chosen),
                local_targets=sum(len(r["local"]) for r in chosen),
                direct_positions=sum(bool(r["direct"]) for r in chosen),
                direct_targets=sum(len(r["direct"]) for r in chosen),
                required_positions=sum(bool(r["required"]) for r in chosen),
                required_targets=len({t for r in chosen for t in r["required"]}),
                joint_targets=len(joint))


def aggregate(subset):
    flags = [r for r in subset if r["hit"]]
    counts = lambda rows: dict(sorted(Counter(r["status"] for r in rows).items()))
    repeated = Counter((r["qid"], r["hit"]["sid"], r["hit"]["start"], r["hit"]["end"]) for r in flags)
    flagged = tally(subset, "hit")
    return dict(positions=len(subset), local_positions=sum(bool(r["local"]) for r in subset),
                direct_positions=sum(bool(r["direct"]) for r in subset),
                direct_targets=sum(len(r["direct"]) for r in subset),
                broad=tally(subset, "broad"), primary=flagged, overlap=sum(r["broad"] for r in flags),
                flags_by_review=counts(flags), direct_by_review=counts([r for r in subset if r["direct"]]),
                direct_target_status=dict(sorted(Counter(r["status"] for r in subset for _ in r["direct"]).items())),
                complete_targets=sum(len(r["complete"]) for r in flags),
                complete_positions=sum(bool(r["complete"]) for r in flags),
                complete_questions=len({r["qid"] for r in flags if r["complete"]}),
                assisted=counts([r for r in flags if r["hit"]["proposal_overlap"]]),
                source_only=counts([r for r in flags if not r["hit"]["proposal_overlap"]]),
                duplicate_groups=sum(v > 1 for v in repeated.values()),
                duplicate_excess=sum(v-1 for v in repeated.values() if v > 1))


def main():
    ap = ArgumentParser()
    ap.add_argument("--check", action="store_true")
    check = ap.parse_args().check
    rows = join()
    summary = {f"P{k}": aggregate([r for r in rows if r["panel"] == k]) for k in range(1, 4)}
    summary["all"] = aggregate(rows)
    for name, data in (("joined", rows), ("summary", summary)):
        save(OUT / (name + ".json"), (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode(), check)
    print(json.dumps(summary["all"]))
    for k in ("P1", "P2", "P3"):
        print(k, summary[k]["primary"], summary[k]["direct_target_status"])


if __name__ == "__main__":
    main()
