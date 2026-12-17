"""Diagnostic ablations. Never infer study identity from the reference answer."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import alignment, grounded_rank as rank
from medharness.evaluate import digest, read_jsonl
from scripts.grounded_rank import CachedJudge, demo_gold, load_answer, natural, synthetic, units

# Manual annotation of the question titles for the single-study synthetic set.
# Only the series name is supplied for R24, never the discovery study.
STUDIES = """Silver Arch|Lumen Grove|Ash Channel|Fernbank|Otterglass|Iron Petal|Amber Keel|Pearl Slope|Quartz Ledge|Elm Bell|Delta Thimble|Nacre-6|Juniper Wake|Violet Shoal|Wren Harbor|Oxbow Lens|Redwood Coil|Briar Loom|Aster Quay|Moss Vale|Kestrel Fen|Sun Ferry|Harrow Finch|Marrow Sound""".split("|")


def study_pairs():
    questions = alignment.index(read_jsonl("eval/alignment_ranking.jsonl"))
    titles = {f"R{i:02}": name for i, name in enumerate(STUDIES, 1)}
    if questions.keys() != titles.keys():
        raise ValueError("Study inventory changed")
    for item in synthetic():
        uid = item["id"]
        if titles[uid] not in questions[uid]["question"]:
            raise ValueError("The assigned study is absent from the question")
        yield dict(item, study=titles[uid])


def flatten(atomic):
    return {qid: {f"{nid}/{i}": text for nid, group in specs.items() for i, text in enumerate(group, 1)}
            for qid, specs in atomic.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("--root", type=Path, default=Path("data/astra/eval"))
    p.add_argument("--workers", type=int, default=16)
    args = p.parse_args()
    root = args.directory
    baseline = json.loads((root / "synthetic.json").read_text())
    old = alignment.index(baseline["rows"])
    gold = demo_gold()
    atomic = units(gold)
    flat = flatten(atomic)
    if baseline["protocol"] != rank.PROTOCOL or baseline["inputs"] != digest(list(synthetic())):
        raise ValueError("Stale original synthetic run")
    ask = CachedJudge(baseline["config"], root / "cache")

    def scoped(item):
        payload, uid = item["payload"], item["id"]
        a, b = [rank.on_answer(payload["targets"], payload[key], ask, study=item["study"], context="inline") for key in "ab"]
        for result, key in zip((a, b), "ab"):
            if result["sentence_reviews"] != old[uid][key]["sentence_reviews"]:
                raise ValueError("Changed citation judgment")
        return dict(id=uid, group=item["group"], a=a, b=b, expected=item["expected"],
                    earlier=old[uid]["scalar"], scalar=rank.winner(a["proxy_f1"], b["proxy_f1"]))

    def atom_pair(row):
        return dict(id=row["id"], qid=row["qid"], arms=row["arms"], **rank.assess(**row["payload"], ask=ask))

    def compact(qid):
        answer = load_answer(args.root, "C-model-raw", qid)
        parents = rank.on_answer(list(gold[qid].values()), answer, ask)
        parts = rank.on_answer(list(flat[qid].values()), answer, ask)
        facts = []
        for i, nid in enumerate(gold[qid]):
            sub = [r for k, r in zip(flat[qid], parts["targets"]) if k.startswith(nid + "/")]
            facts.append(dict(id=nid, whole=parents["targets"][i]["grounded"], total=len(sub),
                              passed=sum(r["grounded"] for r in sub)))
        return dict(qid=qid, facts=facts, original=parents, split=parts)

    with ThreadPoolExecutor(args.workers) as pool:
        for name, fn, tasks in [("scope", scoped, list(study_pairs())),
                                ("atomic_pair", atom_pair, list(natural(args.root, flat))),
                                ("compact", compact, list(gold))]:
            results = list(pool.map(fn, tasks))
            report = dict(protocol=rank.PROTOCOL, retry_protocol=rank.RETRY_PROTOCOL, config=ask.cfg,
                          workers=args.workers, atomic=digest(atomic), inputs=digest(tasks), rows=results)
            (root / (name + ".json")).write_text(json.dumps(report, indent=2))
            print(name, len(results), flush=True)


if __name__ == "__main__":
    main()
