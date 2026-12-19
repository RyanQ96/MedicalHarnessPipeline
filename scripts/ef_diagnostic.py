"""Offline overlap audit for W18 A1 and EF1 A. Never run this during generation."""
import json
from pathlib import Path
import random

from scripts.w7_blind import packet
from scripts.w8_blind import score


def read(path):
    return json.loads(path.read_bytes())


def identity(arm, row):
    return row["text"], tuple((i, arm["refs"][i]["excerpt"]) for i in row["spans"])


def old_packets(folder, questions):
    rng = random.Random(781342)
    packets, gold = {}, []
    for n, case in enumerate(questions, 1):
        g = dict(qid=case["id"], question=case["question"],
                 nuggets=[dict(id=f"n{i}", text=t) for i, t in enumerate(case["targets"], 1)])
        traces = {}
        for a in ("A1", "A3", "R1", "R3"):
            arm = case["arms"][a]
            traces[a] = dict(qid=g["qid"], question=g["question"], answer=arm["answer"],
                             spans={i: {"text": ref["excerpt"]} for i, ref in arm["refs"].items()})
        packets[str(n)] = packet(g, traces, rng, allow_empty=True)
        gold.append(g)
    if ({i: p[1] for i, p in packets.items()} != read(folder / "key.json")
            or score(gold, packets, read(folder / "first.json"), read(folder / "second.json"))
            != read(folder / "votes.json")):
        raise ValueError("Failed to reconstruct W18 masking")
    return packets


def audit(root):
    prior = root / "w18"
    previous = read(prior / "notebook.json")["questions"]
    current = read(root / "ef/notebook.json")["questions"]
    old = read(prior / "votes.json")["A1"]
    packets = old_packets(prior, previous)
    report = dict(same_answer=[], same_text_only=[], shared_sentences=0, changed_support=[],
                  prior_credited=[], prior_groups_present=[], prior_groups_present_lost=[],
                  prior_groups_absent_lost=[], new_credit=[], same_answer_lost=[], same_answer_gained=[],
                  matching_positions={}, matched_group_examples={})
    for i, (before, after) in enumerate(zip(previous, current, strict=True), 1):
        if any(before[k] != after[k] for k in ("id", "question", "targets")):
            raise ValueError("Different panels")
        a, b = before["arms"]["A1"], after["arms"]["A"]
        a_rows = [identity(a, row) for row in a["answer"]]
        b_rows = [identity(b, row) for row in b["answer"]]
        same = a_rows == b_rows
        if same:
            report["same_answer"].append(i)
        elif [s[0] for s in a_rows] == [s[0] for s in b_rows]:
            report["same_text_only"].append(i)
        doc, key = packets[str(i)]
        ids, = [doc["answers"][alias] for alias in key if "A1" in key[alias]]
        present = {}
        for pos, (sid, row) in enumerate(zip(ids, a_rows, strict=True)):
            if row in b_rows:
                present[sid] = b_rows.index(row) + 1
                if a["answer"][pos]["support"] != b["answer"][b_rows.index(row)]["support"]:
                    report["changed_support"].append(dict(question=i, old_position=pos + 1,
                                                          new_position=present[sid]))
        report["shared_sentences"] += len(present)
        report["matching_positions"][str(i)] = [[ids.index(j) + 1, k] for j, k in present.items()]
        for tid, v in b["targets"].items():
            if v["credited"] != (b["votes"][int(tid.split(".")[1])-1] == 2):
                raise ValueError("Different reader status")
            if old[tid]["both"]:
                report["prior_credited"].append(tid)
                matched = all(any(set(group) <= present.keys() for group in reader)
                              for reader in old[tid]["groups"])
                if matched:
                    report["prior_groups_present"].append(tid)
                    report["matched_group_examples"][tid] = [
                        [present[sid] for sid in next(group for group in reader if set(group) <= present.keys())]
                        for reader in old[tid]["groups"]]
                if not v["credited"]:
                    category = "prior_groups_present_lost" if matched else "prior_groups_absent_lost"
                    report[category].append(tid)
                    if same:
                        report["same_answer_lost"].append(tid)
            elif v["credited"]:
                report["new_credit"].append(tid)
                if same:
                    report["same_answer_gained"].append(tid)
    return report


if __name__ == "__main__":
    print(json.dumps(audit(Path("docs/results")), indent=2))
