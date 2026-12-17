"""Create a small targeted offline review, using only original answer and citation text."""
import argparse
import json
from pathlib import Path

from medharness import alignment as al
from medharness.evaluate import digest, read_jsonl
from scripts import blind_calibration as form
from scripts.alignment_audit import reviewed_sentences

# These are diagnostic cases and controls, not a random accuracy sample.
# Scope the task to the displayed passage. No clinical consensus is presumed.
ITEMS = (
    (1, 3, (1, 4)), (2, 4, (4, 5)), (3, 5, (1, 2, 3, 4, 5)),
    (5, 6, (3, 4)), (5, 8, (5, 6, 7)), (6, None, (3,)),
    (5, 9, (7, 8)), (5, 3, (1,)),
)


def make_panel(root):
    gold = al.index(read_jsonl("eval/demo_gold_v2.jsonl"), "qid")
    if digest(list(gold.values())) != al.DEMO_HASH:
        raise ValueError("Wrong Demo gold")
    rows = read_jsonl(root / "answers.jsonl")
    answers = {r["metadata"]["info_need_id"]: r for r in rows}
    if len(rows) != len(answers) or answers.keys() != gold.keys():
        raise ValueError("Missing or duplicate answers")
    public, private = [], {}
    for q, n, ids in ITEMS:
        qid = f"PMT2_{q}"
        g, a = gold[qid], answers[qid]
        t = json.loads((root / "traces" / f"{qid}.json").read_text())
        sentences = reviewed_sentences(a, t)
        if g["question"] != t["question"]:
            raise ValueError("Question mismatch")
        if n is None:
            i, = ids
            item = dict(task="support", **sentences[i-1])
        else:
            item = dict(task="match", claim="\n".join(sentences[i-1]["claim"] for i in ids),
                        question=g["question"], nugget=al.index(g["nuggets"])[f"n{n}"]["text"])
        uid = digest(["alignment-review", item])[:20]
        public.append(form.public_item(dict(item, id=uid)))
        private[uid] = dict(qid=qid, nid=f"n{n}" if n else None, sentences=ids, answer_hash=digest(a))
    return form.batch(public), private


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("data/astra/eval/C-model-raw"))
    args = p.parse_args()
    data, private = make_panel(args.root)
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "blind.jsonl").write_text("".join(json.dumps(x) + "\n" for x in data["items"]))
    (args.out / "private.json").write_text(json.dumps(private, indent=2))
    (args.out / "review.html").write_text(form.render(data))
    print(len(data["items"]), data["batch_sha256"])


if __name__ == "__main__":
    main()
