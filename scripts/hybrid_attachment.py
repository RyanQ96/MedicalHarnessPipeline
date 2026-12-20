"""One retrospective correction, retaining the original decisions and scores."""
import json
from pathlib import Path

from medharness.hybrid_attachment import apply
from scripts.hybrid_run import load


def main():
    root = Path("data/hybrid")
    paths = {(p["arm"], p["qid"]): p for p in load(root / "checkpoint/paths.jsonl")}
    result = {}
    for label in ("first", "repeat"):
        vetoed, kept = [], []
        originals = 0
        with (root / "run" / (label + ".jsonl")).open() as source:
            records = [json.loads(line) for line in source]
        if len(records) != len(paths) or {(r["arm"], r["qid"]) for r in records} != paths.keys():
            raise ValueError("Panel changed")
        for r in records:
            x = paths[r["arm"], r["qid"]]
            answer, reject = apply(x, r["answer"])
            if reject and answer != x["answer"] or not reject and answer != r["answer"]:
                raise ValueError("A replacement was made")
            if not r["decision"]["accepted"]:
                originals += 1
                if reject or answer != x["answer"]:
                    raise ValueError("An unchanged path was modified")
                continue
            row = dict(arm=r["arm"], qid=r["qid"], cid=r["decision"]["cid"])
            (vetoed if reject else kept).append(row)
        result[label] = dict(unchanged_controls=originals, kept=kept, vetoed=vetoed)
    stamp = Path("docs/results/hybrid/attachment.json")
    payload = json.dumps(result, indent=2) + "\n"
    if not stamp.exists():
        stamp.write_text(payload)
    if stamp.read_text() != payload:
        raise ValueError("Post-run regression changed")
    print(result)


if __name__ == "__main__":
    main()
