"""Optional display supplement for rejected candidate rows. Never used for scores."""
import argparse
import json
from pathlib import Path

from scripts.w14_run import ARMS


def excluded(trace):
    stages = {e["stage"]: e for e in trace["events"]}
    pool = stages.get("scope_pool", {}).get("candidates", {})

    def flagged(stage):
        response = stages.get(stage, {}).get("response") or {}
        return {r["id"] for r in response.get("violations", []) if r["reason"].strip()}

    rejected = flagged("scope_revision") & flagged("scope_appeal")
    result = []
    for code, row in pool.items():
        if code not in rejected or row in trace["answer"]:
            continue
        refs = []
        for sid in row["spans"]:
            sp = trace["spans"][sid]
            doc = trace["docs"][sp["key"]]
            url = (f"https://pubmed.ncbi.nlm.nih.gov/{doc['pmid']}/" if doc.get("pmid")
                   else f"https://pmc.ncbi.nlm.nih.gov/articles/{doc['pmcid']}/")
            refs.append(dict(title=doc["title"] or sp["key"], excerpt=sp["text"], url=url))
        result.append(dict(code=code, text=row["text"], sources=refs))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    rows = {}
    for question in json.loads((root / "w14.json").read_text())["questions"]:
        qid = question["id"]
        rows[qid] = {a: excluded(json.loads((root / "run"/a/"traces"/(qid+".json")).read_text())) for a in ARMS}
    (root / "removed.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
