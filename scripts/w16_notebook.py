"""Assemble a compact, offline comparison after masking and scoring are complete."""
import json
from pathlib import Path
import sys

from scripts.w8_metrics import fact_id
from scripts.w16_measure import ARMS


def read(path):
    return json.loads(path.read_text())


def sources(trace, answers, events):
    ids = dict.fromkeys(sid for row in answers for sid in row["spans"])
    for event in events:
        if event["stage"] == "binding_graph":
            ids.update(dict.fromkeys(event["spans"].values()))
    result = {}
    for sid in ids:
        span = trace["spans"][sid]
        doc = trace["docs"][span["key"]]
        result[sid] = dict(title=doc["title"], excerpt=span["text"])
    return result


def package(root):
    questions, dev = [], []
    votes, support = read(root/"votes.json"), read(root/"support.json")
    for g in map(json.loads, (root/"locked/gold.jsonl").read_text().splitlines()):
        qid = g["qid"]
        arms = {}
        for name in ARMS:
            trace = read(root/"run"/name/"traces"/(qid+".json"))
            events = [e for e in trace["events"] if e["stage"].startswith("binding_")]
            answer = []
            for row, code in zip(trace["answer"], support["inputs"][name][qid], strict=True):
                v = support["reviews"][code]["result"]
                answer.append(dict(row, support=v["support"], reason=v["reason"], overreach=v["overreach"]))
            labels = [votes[name][fact_id(qid, t["id"])] for t in g["nuggets"]]
            arms[name] = dict(answer=answer, refs=sources(trace, answer, events), events=events,
                              votes=[int(v["first"]) + int(v["second"]) for v in labels])
        questions.append(dict(id=qid, question=g["question"], targets=[t["text"] for t in g["nuggets"]], arms=arms))
    for i in (7, 9):
        trace = read(root/f"previous/run/B2/traces/W14_EXT_{i:02d}.json")
        d = read(root/f"dev-{i:02d}-D.json")
        if d["old"] != trace["answer"] or d["question"] != trace["question"]:
            raise ValueError("Development baseline mismatch")
        dev.append(dict(d, id=f"Q{i}", refs=sources(trace, d["new"], d["events"])))
    return dict(questions=questions, dev=dev)


if __name__ == "__main__":
    root = Path(sys.argv[1])
    (root/"notebook.json").write_text(json.dumps(package(root), ensure_ascii=False))
