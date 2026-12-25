"""Collect two-stage judge verdicts from a workflow journal into <run>/eval/judge_results.json.

  python -m spark2.judge_collect --journal .../journal.jsonl --run runs/X [--tag r1]
"""
import argparse
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--journal", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.journal) if l.strip()]
    label = {r["agentId"]: r["label"] for r in rows if r.get("type") == "started"}
    got = {}
    for r in rows:
        if r.get("type") != "result" or not isinstance(r.get("result"), dict):
            continue
        lab = label.get(r["agentId"], "")
        stage, qid, reader = (lab.split(":") + ["", "", ""])[:3]
        got.setdefault((qid, reader), {})[stage] = r["result"]
    out = []
    for (qid, reader), d in sorted(got.items()):
        if "U" in d and "ME" in d:
            out.append(dict(qid=qid, reader=reader, u=d["U"], v=d["ME"]))
    path = Path(a.out or Path(a.run) / "eval" / "judge_results.json")
    path.write_text(json.dumps(out, indent=1))
    print(f"{len(out)} complete reader verdicts -> {path}")


if __name__ == "__main__":
    main()
