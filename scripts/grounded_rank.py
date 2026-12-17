"""Reproducible offline calibration and answer ranking. Run from the repository root."""
import argparse
import json
import random
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from medharness import alignment, evaluate, grounded_rank as rank
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from medharness.llm import LLM
from scripts.alignment_audit import reviewed_sentences


class CachedJudge:
    """Share only identical requests within this model and protocol. Repeats use separate roots."""

    def __init__(self, cfg, directory):
        self.cfg, self.directory = cfg, directory
        self.llm, self.lock, self.requests = LLM(**cfg), threading.Lock(), {}
        directory.mkdir(parents=True, exist_ok=True)

    def __call__(self, payload):
        protocol = rank.SCOPE_PROTOCOL if "implicit_study" in payload else rank.PROTOCOL
        key = digest([protocol, self.cfg, payload])
        with self.lock:
            first = key not in self.requests
            if first:
                self.requests[key] = Future()
            future = self.requests[key]
        if first:
            try:
                value = None
                if not (self.directory / (key + ".json")).exists():
                    value = dict(rank.judge(self.llm, payload), key=key)
                future.set_result(evaluate._canonical_judgment(self.directory, key, value))
            except Exception as error:
                future.set_exception(error)
        return future.result()


def demo_gold():
    gold = read_jsonl("eval/demo_gold_v2.jsonl")
    if digest(gold) != alignment.DEMO_HASH:
        raise ValueError("Changed original references")
    return {r["qid"]: {n["id"]: n["text"] for n in r["nuggets"]} for r in gold}


def units(gold):
    data = read_jsonl("eval/demo_gold_atomic.jsonl")
    if list(gold) != [r["qid"] for r in data]:
        raise ValueError("Atomic questions do not match the reference")
    result = {}
    for row in data:
        q = row["qid"]
        if list(gold[q]) != [n["id"] for n in row["nuggets"]]:
            raise ValueError("Changed or duplicated reference")
        result[q] = {}
        for n in row["nuggets"]:
            texts = n["units"]
            if not texts or not rank.strings(texts) or not rank.strings(n["review"]):
                raise ValueError("Invalid decomposition")
            result[q][n["id"]] = texts
        flat = [t for group in result[q].values() for t in group]
        if len(flat) != len(set(flat)):
            raise ValueError("Repeated unit within a question")
    return result


def controls():
    for f in ("alignment_controls", "alignment_transfer", "judge_contrasts"):
        for row in read_jsonl(f"eval/{f}.jsonl"):
            if row.get("task") == "support":
                payload = rank.passage_input(row["excerpts"], row["claim"])
            else:
                payload = rank.passage_input(row["sentences"] if "sentences" in row else [row["claim"]], row["nugget"])
            yield dict(group=f, id=row["pair_id"], expected=row["expected"], payload=payload)
    for row in read_jsonl("eval/judge_v2_cases.jsonl"):
        yield dict(group="legacy", id=row["case_id"], expected=row["expected_match"],
                   payload=rank.passage_input([row["claim"]], row["nugget"]))
    for p in sorted(Path("eval").glob("dev_*_gold.jsonl")):
        for row in read_jsonl(p):
            for target in row["nuggets"]:
                for keep in (True, False):
                    texts = [n["text"] for n in row["nuggets"] if keep or n != target]
                    yield dict(group="dev", id=row["qid"] + "/" + target["id"], expected=keep,
                               payload=rank.passage_input(texts, target["text"]))
    for q, ns in demo_gold().items():
        for nid, text in ns.items():
            yield dict(group="literal", id=q + "/" + nid, expected=True, payload=rank.passage_input([text], text))


def roundtrip(gold, atomic):
    for q, ns in gold.items():
        for nid, text in ns.items():
            unit = atomic[q][nid]
            for i, u in enumerate(unit, 1):
                yield dict(group="forward", id=f"{q}/{nid}/{i}", expected=True,
                           payload=rank.passage_input([text], u))
            yield dict(group="reverse", id=f"{q}/{nid}", expected=True, payload=rank.passage_input(unit, text))


def drop_one(gold, atomic, *, individual=False):
    for q, group in atomic.items():
        for nid, texts in group.items():
            if len(texts) > 1:
                for i in range(len(texts)):
                    target = texts[i] if individual else gold[q][nid]
                    yield dict(id=f"{q}/{nid}/{i+1}", group="missing_unit", expected=False,
                               payload=rank.passage_input(texts[:i] + texts[i+1:], target))


def synthetic(path="eval/alignment_ranking.jsonl"):
    for item in read_jsonl(path):
        def answer(side):
            result = []
            for s in item[side]:
                if (not isinstance(s["refs"], list) or
                        any(type(i) is not int or not 1 <= i <= len(item["excerpts"]) for i in s["refs"])):
                    raise ValueError("Invalid citation")
                result.append(dict(claim=s["text"], excerpts=[item["excerpts"][i-1] for i in s["refs"]]))
            return result
        if item["better"] not in ("a", "b") or not rank.strings(item["excerpts"]):
            raise ValueError("Invalid answer pair")
        yield dict(group=item["category"], id=item["id"], expected=item["better"],
                   payload=rank.pair_input(item["targets"], answer("a"), answer("b")))


def load_answer(root, arm, qid):
    d = root / arm
    ans, = [a for a in read_jsonl(d / "answers.jsonl") if a["metadata"]["info_need_id"] == qid]
    trace = json.loads((d / "traces" / (qid + ".json")).read_text())
    return reviewed_sentences(ans, trace)


def natural(root, gold):
    rng = random.Random(2026121701)
    for x, y in [("A-base1-raw", "A-base2-raw"), ("G-model-raw", "G-base1-raw")]:
        for q, ns in gold.items():
            arms = [x, y]
            rng.shuffle(arms)
            a, b = [load_answer(root, arm, q) for arm in arms]
            yield dict(group=x[0], id=digest([q, arms])[:12], qid=q, arms=arms,
                       payload=rank.pair_input(list(ns.values()), a, b))


def summarize(rows, paired):
    stats = {}
    for group in sorted({r["group"] for r in rows}):
        block = [r for r in rows if r["group"] == group]
        if paired:
            results = {}
            for method in ("forward", "direct", "scalar", "consensus"):
                decided = [r for r in block if r[method] in ("a", "b")]
                results[method] = dict(decided=len(decided), unstable=sum(r[method] == "unstable" for r in block),
                                       correct=sum(r[method] == r["expected"] for r in decided)
                                       if "expected" in block[0] else None)
        else:
            results = {}
            for label in (True, False):
                sample = [r for r in block if r["expected"] == label]
                results[str(label)] = [sum(r["decision"] for r in sample), len(sample)]
        stats[group] = dict(total=len(block), **results)
    return stats


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--config", default="configs/alignment_q35.toml")
    p.add_argument("--root", type=Path, default=Path("data/astra/eval"))
    p.add_argument("--jobs", nargs="+", choices=["controls", "roundtrip", "synthetic", "natural", "drop_one", "drop_individual"],
                   default=["controls", "roundtrip", "synthetic", "natural"])
    p.add_argument("--workers", type=int, default=16)
    args = p.parse_args()
    ask = CachedJudge(load_config(args.config)["llm"], args.out / "cache")
    gold = demo_gold()
    sources = dict(controls=controls, roundtrip=lambda: roundtrip(gold, units(gold)), synthetic=synthetic,
                   natural=lambda: natural(args.root, gold), drop_one=lambda: drop_one(gold, units(gold)),
                   drop_individual=lambda: drop_one(gold, units(gold), individual=True))

    def one(row):
        payload = row["payload"]
        meta = {k: v for k, v in row.items() if k != "payload"}
        if "targets" in payload:
            return dict(meta, **rank.assess(**payload, ask=ask))
        result = ask(payload)
        return dict(meta, key=result["key"], decision=result["supported"])

    with ThreadPoolExecutor(args.workers) as pool:
        for job in args.jobs:
            records = list(sources[job]())
            paired = job in ("synthetic", "natural")
            if paired:
                alignment.index(records)
            rows = list(pool.map(one, records))
            stats = summarize(rows, paired)
            out = dict(protocol=rank.PROTOCOL, retry_protocol=rank.RETRY_PROTOCOL, config=ask.cfg, workers=args.workers,
                       inputs=digest(records), stats=stats, rows=rows)
            (args.out / (job + ".json")).write_text(json.dumps(out, indent=2))
            print(job, stats, flush=True)


if __name__ == "__main__":
    main()
