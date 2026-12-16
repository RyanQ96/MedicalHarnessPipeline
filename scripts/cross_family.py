"""Re-read the fixed W2 pairs locally before joining any private judgments.

Run from the repository root with .venv/bin/python scripts/cross_family.py.
See docs/results/2026-12-16-w3-judge.md for model and server setup.
"""
import argparse
import json
import os
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path

from medharness import calibration
from medharness.evaluate import digest
from medharness.pilot import load


MODEL = "openai/gpt-oss-20b"
REVISION = "6cee5e81ee83917806bbde320786a8fb61efebee"
RUBRIC = digest([calibration.RUBRIC, calibration.SCHEMA])
W2 = {
    "blind": "0f8ab28e93084a3c76b69e7ade4e5f691a15f2edf6ce151511686e7f35215bed",
    "private": "e30e5e095387b33ae21b4094b7ba7905e6e4a7c5c401119b6860af73873c2ae4",
    "reviews": "197d027d407b23468fb8a6adbe1ad3dc3dde1b77f07d6add754b78dcd9e2217d",
}


def frozen(folder, name):
    rows = load(folder / f"{name}.jsonl")
    if digest(rows) != W2[name]:
        raise ValueError(f"Changed W2 {name} data")
    return rows


def localhost(path, payload=None):
    """Direct loopback only. HTTPConnection follows neither redirects nor proxies."""
    conn = HTTPConnection("127.0.0.1", 30003, timeout=180)
    try:
        if payload is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, json.dumps(payload), {"Content-Type": "application/json"})
        reply = conn.getresponse()
        if reply.status != 200:
            raise RuntimeError(f"Local judge returned HTTP {reply.status}")
        return json.load(reply)
    finally:
        conn.close()


class LocalJudge:
    """Keep the W2 messages and schema, budgeting for GPT-OSS reasoning tokens."""

    def chat(self, messages, schema, max_tokens):
        # W2 requests a 320-token answer, with one retry at 1024 on truncation.
        budget = {320: 1536, 1024: 4096}.get(max_tokens, max_tokens)
        body = dict(model=MODEL, messages=messages, temperature=0, seed=0, reasoning_effort="low",
                    max_tokens=budget,
                    response_format=dict(type="json_schema", json_schema=dict(name="output", schema=schema)))
        start = time.monotonic()
        reply = localhost("/v1/chat/completions", body)
        if reply["model"] != MODEL:
            raise ValueError("Wrong local judge")
        choice = reply["choices"][0]
        usage = dict(model=MODEL, revision=REVISION, effort=body["reasoning_effort"],
                     seconds=round(time.monotonic() - start, 3), prompt=reply["usage"]["prompt_tokens"],
                     completion=reply["usage"]["completion_tokens"], finish=choice["finish_reason"])
        if usage["finish"] != "stop":
            return None, usage
        return json.loads(choice["message"]["content"]), usage


def collect(rows, path, workers):
    saved = load(path) if path.exists() and path.stat().st_size else []
    ids = {r["id"] for r in rows}
    done = {r["id"] for r in saved}
    if len(ids) != len(rows) or not done <= ids or len(done) != len(saved):
        raise ValueError("Duplicate or unknown pair IDs")
    for r in saved:
        u = r["usage"]
        if (r["rubric"] != RUBRIC or u["model"] != MODEL or u["revision"] != REVISION or
                u["effort"] != "low" or u["finish"] != "stop" or type(r["decision"]) is not bool):
            raise ValueError("Stale or incomplete review")
    pending = [r for r in rows if r["id"] not in done]
    if pending:
        if Path(localhost("/model_info")["model_path"]).name != REVISION:
            raise ValueError("Expected a pinned local snapshot")
        model = LocalJudge()
        with path.open("a", encoding="utf-8") as out, ThreadPoolExecutor(workers) as pool:
            for review in pool.map(lambda r: calibration.review_one(model, r), pending):
                print(json.dumps(review, ensure_ascii=False), file=out, flush=True)
                saved.append(review)
    return saved


def compare(keys, writer, cross):
    """Observed three-way counts and weighted agreement after the blind read."""
    original = calibration.report(keys, writer)
    independent = calibration.report(keys, cross)
    w = {r["id"]: r["decision"] for r in writer}
    c = {r["id"]: r["decision"] for r in cross}
    paired = {}
    for task in original:
        sample = [k for k in keys if k["task"] == task]
        counts = defaultdict(Counter)
        agree = 0
        for k in sample:
            a, b = w[k["id"]], c[k["id"]]
            counts[k["stratum"]][f"{int(a)}{int(b)}"] += 1
            if a == b:
                agree += 1 / k["probability"]
        paired[task] = dict(observed_writer_cross_by_v2_stratum=counts,
                            weighted_writer_cross_agreement=agree / original[task]["population"])
    return dict(v2_writer=original, v2_cross=independent, paired=paired)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--w2", type=Path, default=Path("data/w2/calibration"))
    parser.add_argument("--out", type=Path, default=Path("data/w3/cross"))
    parser.add_argument("--workers", type=int, choices=range(1, 17), default=12)
    args = parser.parse_args()
    os.umask(0o077)
    args.out.mkdir(parents=True, exist_ok=True)
    rows = frozen(args.w2, "blind")
    cross = collect(rows, args.out / "reviews.jsonl", args.workers)
    keys, writer = frozen(args.w2, "private"), frozen(args.w2, "reviews")
    if any(r["rubric"] != RUBRIC for r in writer):
        raise ValueError("W2 rubric has changed")
    metrics = compare(keys, writer, cross)
    report = dict(model=MODEL, revision=REVISION, rubric=RUBRIC, inputs=W2,
                  writer=writer[0]["usage"]["model"], judge=keys[0]["judge"],
                  calls_completed=len(cross), anchored=sum(r["anchored"] for r in cross),
                  scope="Agreement on fixed development pairs. No human labels.", **metrics)
    text = json.dumps(report, indent=2)
    (args.out / "report.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
