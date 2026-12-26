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
    ap.add_argument("--tag", default="", help="only labels of the form STAGE:TAG:QID:rN")
    ap.add_argument("--u-dir", default="", help="reuse mode: stage-U inventories as <u-dir>/<qid>.<reader>.json")
    ap.add_argument("--merge", action="store_true", help="add to an existing output file instead of replacing it")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.journal) if l.strip()]
    label = {r["agentId"]: r["label"] for r in rows if r.get("type") == "started"}
    got = {}
    for r in rows:
        if r.get("type") != "result" or not isinstance(r.get("result"), dict):
            continue
        parts = label.get(r["agentId"], "").split(":")
        if len(parts) == 4:
            stage, tag, qid, reader = parts
            if a.tag and tag != a.tag:
                continue
        else:
            stage, qid, reader = (parts + ["", "", ""])[:3]
            if a.tag:
                continue
        got.setdefault((qid, reader), {})[stage] = r["result"]
    out = []
    for (qid, reader), d in sorted(got.items()):
        if "U" not in d and a.u_dir and "ME" in d:
            f = Path(a.u_dir) / f"{qid}.{reader}.json"
            if f.exists():
                d["U"] = json.loads(f.read_text())
        if "U" in d and "ME" in d:
            out.append(dict(qid=qid, reader=reader, u=d["U"], v=d["ME"]))
    path = Path(a.out or Path(a.run) / "eval" / "judge_results.json")
    if a.merge and path.exists():
        keep = {(x["qid"], x["reader"]): x for x in json.loads(path.read_text())}
        keep.update({(x["qid"], x["reader"]): x for x in out})
        out = [keep[k] for k in sorted(keep)]
    path.write_text(json.dumps(out, indent=1))
    print(f"{len(out)} complete reader verdicts -> {path}")


if __name__ == "__main__":
    main()
