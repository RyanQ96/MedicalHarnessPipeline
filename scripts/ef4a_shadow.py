"""Post-score parsing diagnostic. No change to EF4A decisions or protected answers."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
from scripts.ef4a_run import archive, crosses, local, errors, spend, rc, LLM, load_config


def positions(question, phrase):
    """Return disjoint exact character ranges. Never synthesize a missing word."""
    if not phrase:
        return []
    if phrase in question:
        begin = question.index(phrase)
        return [[begin, begin + len(phrase)]]
    ranges = []
    cursor = 0
    for word in phrase.split():
        match = re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)").search(question, cursor)
        if not match:
            return []
        if ranges and not question[cursor:match.start()].strip():
            ranges[-1][1] = match.end()
        else:
            ranges.append([match.start(), match.end()])
        cursor = match.end()
    return ranges


def salvage(question, raw):
    records = []
    for n, row in enumerate(raw.get("requests", []), 1):
        invalid, slots, evidence = [], [], []
        for item in row.get("slots", []):
            field, phrase = item.get("field"), item.get("phrase", "").strip()
            if not phrase:
                continue
            loc = positions(question, phrase)
            if not loc or field not in rc.FIELDS:
                invalid.append(item)
            else:
                slots.append(dict(field=field, phrase=phrase))
                evidence.append(loc)
        valid = not invalid and any(s["field"] == "endpoint" for s in slots)
        records.append(dict(request=n, slots=slots, offsets=evidence, invalid=invalid,
                            valid=valid, discontinuous=any(len(r) > 1 for r in evidence)))
    return records


def checked_edges(model, plans, ids, texts, year, bound):
    """B stays frozen. Multi-range slots are leads only and cannot authorize closure."""
    valid = [p for p in plans if p["valid"]]
    edges = crosses(model, [p["slots"] for p in valid], ids, texts, year, bound, conflict=False)
    for row, p in zip(edges, valid):
        row["request"] = p["request"]
        row["discontinuous"] = p["discontinuous"]
        row["shadow"] = rc.OPEN if p["discontinuous"] and row["B"] == rc.YES else row["B"]
        del row["C"]
        errors(row["calls"])
    return edges


def readlines(path):
    return {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}


def main():
    root = Path("data/ef4a")
    out = root / "shadow"
    out.mkdir(exist_ok=False)
    writer = LLM(**load_config("configs/w15_recheck.toml")["verifier"])
    plans = json.loads((root / "run/plans.json").read_text())
    index = {p["question"]: salvage(p["question"], p["plan"]["response"]) for p in plans}
    inputs = readlines(root / "inputs.jsonl")
    original = readlines(root / "run/pairs.jsonl")
    def controls(k):
        row, old = inputs[k], original[k]
        req = index[row["question"]]
        if old["edges"] or not old["bound"]:
            return dict(id=k, state=old["arms"]["B"]["state"], reused=True)
        texts = [row["result"], *row["context"]]
        ids = [f"line{i}" for i in range(1, 1+len(texts))]
        edges = checked_edges(writer, req, ids, texts, None, old["bound"])
        states = [e["shadow"] for e in edges]
        if len(req) != len(edges):
            states.append(rc.OPEN)
        return dict(id=k, state=rc.conjunction(states), reused=False, edges=edges)
    def history(t):
        prior = next(r for r in old if r["qid"] == t["qid"])
        req = index[t["question"]]
        candidates = []
        for c in prior["candidates"]:
            texts, year = local(t, c["ids"])
            edges = checked_edges(writer, req, c["ids"], texts, year, c["bound"])
            candidates.append(dict(c, edges=edges))
        return dict(qid=t["qid"], requirements=req, candidates=candidates)
    old = json.loads((root / "run/history.json").read_text())
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(controls, inputs))
        probes = list(pool.map(history, archive()))
    (out / "controls.json").write_text(json.dumps(results))
    (out / "history.json").write_text(json.dumps(probes))
    labels = readlines(root / "labels.jsonl")
    states = Counter(labels[r["id"]]["expected"] + "/" + r["state"] for r in results)
    summary = dict(matrix=states, reused=sum(r["reused"] for r in results), probes={})
    for t in probes:
        edges = [e for c in t["candidates"] for e in c["edges"]]
        summary["probes"][t["qid"]] = dict(edges=len(edges), outcomes=Counter(e["shadow"] for e in edges),
            leads=sum(e["B"] == rc.YES for e in edges), errors=errors([x for e in edges for x in e["calls"]]))
    Path("docs/results/ef4a/diagnostic.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(summary)


if __name__ == "__main__":
    main()
