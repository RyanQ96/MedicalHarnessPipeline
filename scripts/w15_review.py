"""Prepare blinded incremental reviews after generation, and screen new sentences separately."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import random

from medharness.cli import load_config
from medharness.evaluate import _obj, digest
from medharness.llm import LLM
from scripts.w7_eval import LABELS, SUPPORT, ask


def make(root, history, packets):
    packets.mkdir(exist_ok=False)
    historical = json.loads((history / "w14.json").read_text())
    questions = {q["id"]: q for q in historical["questions"]}
    codes = {name: sha for sha, name in
             (ln.split() for ln in (history/"trace-digests.sha256").read_text().splitlines())}
    samples, inputs = [], {}
    for path in sorted((root/"replay").glob("*.json")):
        r = json.loads(path.read_text())
        q = questions[r["id"]]
        arm = q["arms"][r["base"]]
        trace = root/"previous"/"run"/r["base"]/"traces"/(r["id"]+".json")
        if (hashlib.sha256(trace.read_bytes()).hexdigest() != r["sha256"]
                or codes[str(trace.relative_to(root/"previous"))] != r["sha256"]):
            raise ValueError("Mismatched upstream trace")
        for action, outcome in r["actions"].items():
            if not outcome["additions"]:
                continue
            additions = [a["audit"] for a in outcome["additions"]]
            for x in additions:
                inputs[digest(x)] = x
            baseline = [dict(sentence=row["text"], excerpts=[arm["refs"][i]["excerpt"] for i in row["refs"]])
                        for row in arm["answer"]]
            samples.append((dict(path=path.name, action=action, ids=[digest(x) for x in additions]),
                            dict(question=q["question"], targets=q["targets"], baseline=baseline,
                                 candidates=[dict(sentence=x["sentence"], excerpts=x["excerpts"]["r1"])
                                             for x in additions])))
    random.Random(17329).shuffle(samples)
    key = {}
    for i, (index, packet) in enumerate(samples, 1):
        name = f"p{i:02d}"
        key[name] = index
        (packets/(name+".json")).write_text(json.dumps(packet, ensure_ascii=False))
    (root/"case-map.json").write_text(json.dumps(key, indent=2))
    print(len(key), "changes", len(inputs), "distinct support inputs", flush=True)
    return inputs


def screen(inputs):
    cfg = load_config("configs/judge_v2.toml")["llm"]
    llm = LLM(**cfg)
    schema = _obj(dict(r1_contributes=dict(type="boolean"), support=dict(type="string", enum=LABELS),
                       overreach=dict(type="boolean"), reason=dict(type="string")))

    def one(item):
        key, payload = item
        result, _ = ask(llm, SUPPORT, payload, schema)
        if result["support"] in ("full", "partial") and not result["r1_contributes"]:
            raise ValueError("Support missing citation")
        return key, result

    with ThreadPoolExecutor(6) as pool:
        return dict(pool.map(one, inputs.items()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("packets", type=Path)
    args = p.parse_args()
    requests = make(args.root, Path("docs/results/w14"), args.packets)
    (args.root/"support.json").write_text(json.dumps(screen(requests), ensure_ascii=False, indent=2))
