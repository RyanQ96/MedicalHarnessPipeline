"""Reference-free, sentence-local W7 support screen for each distinct sentence and evidence pair."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from medharness.cli import load_config
from medharness.evaluate import _obj, digest, read_jsonl
from medharness.llm import LLM
from scripts.w7_eval import LABELS, SUPPORT, ask
from scripts.w9_run import ARMS


def material(trace, row):
    # Local identifiers make the support test invariant to unrelated citations.
    keys, excerpts = {}, {}
    for sid in row["spans"]:
        sp = trace["spans"][sid]
        ref = keys.setdefault(sp["key"], f"r{len(keys) + 1}")
        excerpts.setdefault(ref, []).append(sp["text"])
    if not excerpts:
        raise ValueError("Empty citation")
    return dict(sentence=row["text"], excerpts=excerpts)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=10)
    p.add_argument("--arms", choices=[ARMS, "AWBD", "ABGD", "ARFTG", "ABVCDE", "H", "W14", "W18", "W19", "ABC", "ACWD", "XL"], default=ARMS)
    args = p.parse_args()
    cfg = load_config("configs/judge_v2.toml")["llm"]
    llm = LLM(**cfg)
    requests, inputs = {}, {}
    if args.arms == "W14":
        from scripts.w14_run import ARMS as arms
    elif args.arms == "W18":
        from scripts.w18_run import ARMS as arms
    elif args.arms == "W19":
        from scripts.w19_run import ARMS as arms
    else:
        arms = args.arms
    for key in arms:
        run = args.run / key
        inputs[key] = {}
        for row in read_jsonl(run / "answers.jsonl"):
            qid = row["metadata"]["info_need_id"]
            t = json.loads((run / "traces" / (qid + ".json")).read_text())
            ids = []
            for sentence in t["answer"]:
                payload = material(t, sentence)
                code = digest([cfg, SUPPORT, LABELS, payload])
                if requests.setdefault(code, payload) != payload:
                    raise ValueError("Input collision")
                ids.append(code)
            inputs[key][qid] = ids

    def assess(item):
        code, payload = item
        props = {r + "_contributes": dict(type="boolean") for r in payload["excerpts"]}
        schema = _obj(dict(props, support=dict(type="string", enum=LABELS),
                           overreach=dict(type="boolean"), reason=dict(type="string")))
        result, usage = ask(llm, SUPPORT, payload, schema)
        if result["support"] in ("full", "partial") and not any(result[k] for k in props):
            raise ValueError("Support missing citation")
        return code, dict(result=result, tokens=usage["prompt"] + usage["completion"])

    with ThreadPoolExecutor(args.workers) as pool:
        reviews = dict(pool.map(assess, requests.items()))
    args.out.write_text(json.dumps(dict(model=cfg["model"], inputs=inputs, reviews=reviews), ensure_ascii=False))
    print(f"Audited {len(reviews)} distinct sentence and evidence pairs")


if __name__ == "__main__":
    main()
