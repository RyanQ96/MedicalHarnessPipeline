"""Controlled G1 tail: only call the model for new checks on verified v2 exports.

Use with a separate output directory. Time and ledger exclude the entire v2 prefix.
"""

import argparse
import asyncio
import hashlib
import json
import time
from pathlib import Path

from medharness.pilot import audit
from spark2.guarded import guard
from spark2.llm import LLM, usage_summary
from spark2.pipeline import to_submission
from spark2.run import _provenance


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def load_prefix(run, questions, settlement_sha):
    if digest(run / "settled.json") != settlement_sha:
        raise ValueError("run seal does not match")
    seal = json.loads((run / "settled.json").read_bytes())
    summary = json.loads((run / "summary.json").read_bytes())
    provenance = summary["provenance"]
    if not (
        seal["valid"]
        and seal["base"] == provenance["commit"]
        and not provenance["dirty"]
        and seal["questions"] == digest(questions)
        and seal["answers"] == digest(run / "answers.jsonl")
        and seal["summary"] == digest(run / "summary.json")
        and not summary["failures"]
    ):
        raise ValueError("unsettled, dirty or mismatched source")
    items = [json.loads(x) for x in questions.read_text().splitlines()]
    answers = [json.loads(x) for x in (run / "answers.jsonl").read_text().splitlines()]
    if (
        not items
        or len(items) != len(seal["inputs"])
        or len(items) != len({q["info_need_id"] for q in items})
    ):
        raise ValueError("incomplete question roster")
    traces = []
    for question, answer in zip(items, answers, strict=True):
        key = question["info_need_id"]
        if Path(key).name != key or not key:
            raise ValueError("invalid question key")
        p = run / "traces" / (key + ".json")
        if digest(p) != seal["inputs"][key]:
            raise ValueError("source trace changed")
        t = json.loads(p.read_bytes())
        if t["qid"] != key or t["question"] != question["info_need"] or to_submission(t) != answer:
            raise ValueError("baseline export mismatch")
        traces.append(t)
    return traces, answers


async def experiment(a):
    traces, originals = load_prefix(a.run, a.questions, a.seal)
    out = a.out
    out.mkdir(exist_ok=False)
    llm = LLM(url=f"http://127.0.0.1:{a.port}/v1", max_inflight=16)
    start = time.monotonic()

    async def one(t):
        since = time.monotonic()
        try:
            await guard(t, llm)
            return to_submission(t), None
        except Exception as exc:
            return None, str(exc)[:300]
        finally:
            t["tail_latency_s"] = time.monotonic() - since

    try:
        results = await asyncio.gather(*(one(t) for t in traces))
    finally:
        await llm.close()
        (out / "ledger.jsonl").write_text("".join(json.dumps(r) + "\n" for r in llm.ledger))
    records = []
    for t, orig, (ans, err) in zip(traces, originals, results, strict=True):
        records.append(
            dict(
                qid=t["qid"],
                error=err,
                changed=bool(ans and orig != ans),
                incremental_s=t["tail_latency_s"],
                audit=t.get("guarded"),
                final=t["final"] if ans else None,
            )
        )
    (out / "changes.json").write_text(json.dumps(records, indent=2, ensure_ascii=False))
    valid = [ans for ans, _ in results if ans is not None]
    checks = audit(valid) if valid else {"warnings": ["no candidates"]}
    complete = len(valid) == len(traces) and not checks["warnings"]
    if complete:
        (out / "answers.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in valid)
        )
    summary = dict(
        kind="G1 paired tail only",
        source_seal=a.seal,
        questions=len(traces),
        completed=len(valid),
        complete=complete,
        changed=[r["qid"] for r in records if r["changed"]],
        failures={r["qid"]: r["error"] for r in records if r["error"]},
        warnings=checks["warnings"],
        incremental_wall_s=time.monotonic() - start,
        incremental_usage=usage_summary(llm.ledger),
        provenance=_provenance(),
        checks_sha256=digest(Path(__file__).with_name("guarded.py")),
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary))
    if not complete:
        raise SystemExit("incomplete candidate; no submission file created")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("run", "questions", "out"):
        ap.add_argument("--" + arg, type=Path, required=True)
    ap.add_argument("--seal", required=True)
    ap.add_argument("--port", type=int, required=True)
    asyncio.run(experiment(ap.parse_args()))


if __name__ == "__main__":
    main()
