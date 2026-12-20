"""Shared shadow diagnostic for reader proposals, independent of offline targets."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from scripts.ef4a_run import archive, local, rc, LLM, load_config, errors, spend
from scripts.ef4a_shadow import checked_edges
from scripts.ef4b_extract import frozen_inputs, METHODS


def inputs(path):
    frozen = {(r["qid"], r["event"]): r for r in frozen_inputs()}
    expected = {(q, e, m) for q, e in frozen for m in METHODS}
    for line in path.read_text().splitlines():
        row = json.loads(line)
        qid, n = row["qid"], row["event"]
        expected.remove((qid, n, row["method"]))
        batch = frozen[qid, n]
        if (row["key"] != batch["key"] or row["sources"] != batch["sources"]
                or len(row["rows"]) > 4 or not row["usage"]
                or row["usage"]["completion"] > 1400):
            raise ValueError("Reader budget, transport or source mismatch")
        for r in row["rows"]:
            ids = [r["result"], *r["context"]]
            if len(ids) > 5 or len(ids) != len(set(ids)) or not set(ids) <= set(row["sources"]):
                raise ValueError("Unexpected nomination")
        yield row
    if expected:
        raise ValueError("Missing batch")


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, default=Path("data/ef4b/run"))
    args = p.parse_args()
    qplans = {r["qid"]: r["requirements"] for r in json.loads(
        Path("data/ef4a/shadow/history.json").read_text())}
    records = {t["qid"]: t for t in archive()}
    requests = {}
    for batch in inputs(args.run / "batches.jsonl"):
        for r in batch["rows"]:
            key = (batch["qid"], tuple([r["result"], *r["context"]]))
            requests.setdefault(key, set()).add(batch["method"])
    model = LLM(**load_config("configs/w15_recheck.toml")["verifier"])

    def one(item):
        (q, ids), methods = item
        texts, year = local(records[q], ids)
        ok, event = rc.bind(model, texts)
        edges = checked_edges(model, qplans[q], ids, texts, year, ok)
        calls = [event] + [x for e in edges for x in e["calls"]]
        return dict(qid=q, ids=ids, methods=sorted(methods), bound=ok, blind=event, edges=edges,
                    tokens=spend(calls), errors=errors(calls))

    print("Unique nominees across arms", len(requests), flush=True)
    with (args.run / "matches.jsonl").open("x") as out, ThreadPoolExecutor(8) as pool:
        for r in pool.map(one, requests.items()):
            print(json.dumps(r), file=out, flush=True)


if __name__ == "__main__":
    main()
