"""Run the v2 pipeline over a question file with cross-question concurrency.

  python -m spark2.run --questions eval/demo_questions.jsonl --out runs/v2-demo [--qids A,B] [--concurrency 16]

Writes <out>/answers.jsonl (official rows), <out>/traces/<qid>.json, <out>/summary.json (batch wall clock,
per-question latency, per-stage tokens/latency, failures).
"""
import argparse
import asyncio
import json
import os
import time
from pathlib import Path

T_PROCESS = time.time()


def _provenance():
    import hashlib
    import subprocess
    root = Path(__file__).resolve().parent.parent
    def git(*args):
        try:
            return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10).stdout.strip()
        except Exception:
            return ""
    return dict(commit=git("rev-parse", "HEAD"), dirty=bool(git("status", "--porcelain", "spark2")),
                prompts_sha256=hashlib.sha256((root / "spark2" / "prompts.py").read_bytes()).hexdigest(),
                pipeline_sha256=hashlib.sha256((root / "spark2" / "pipeline.py").read_bytes()).hexdigest())


def load_questions(paths, qids=None):
    out = []
    for p in paths:
        for line in open(p, encoding="utf-8"):
            if line.strip():
                r = json.loads(line)
                qid = r.get("info_need_id") or r.get("qid")
                q = r.get("info_need") or r.get("question")
                out.append((qid, q))
    if qids:
        keep = set(qids)
        out = [x for x in out if x[0] in keep]
    return out


async def main_async(a):
    from medharness import pilot

    from .llm import LLM, usage_summary
    from .pipeline import Pipeline, UnsupportedDraft, to_submission

    cfg = json.loads(a.cfg) if a.cfg else {}
    compact = cfg.get("compact_verify", False)
    qids = a.qids.split(",") if a.qids else None
    frozen = {}
    if a.frozen_traces:
        if not compact or not cfg.get("bound_throughput"):
            raise ValueError("--frozen-traces requires bound_throughput and compact_verify")
        for path in a.frozen_traces:
            source = json.loads(Path(path).read_text(encoding="utf-8"))
            qid = source["qid"]
            if qids and qid not in qids:
                continue
            if qid in frozen:
                raise ValueError(f"duplicate frozen qid {qid}")
            frozen[qid] = source
        questions = [(key, tr["question"]) for key, tr in frozen.items()]
    else:
        questions = load_questions(a.questions, qids)
    out = Path(a.out)
    if compact:
        keys = {key for key, _ in questions}
        if not keys or len(keys) != len(questions) or (qids and set(qids) != keys):
            raise ValueError("empty, duplicate or missing question IDs")
        if any(not isinstance(k, str) or not k or Path(k).name != k for k in keys):
            raise ValueError("unsafe question ID")
        if out.exists() and any(out.iterdir()):
            raise ValueError("use a fresh output directory for compact verification")
    (out / "traces").mkdir(parents=True, exist_ok=True)
    t_load = time.time()
    retriever = reranker = None
    if not a.frozen_traces:
        from .search import Reranker, Retriever
        retriever = Retriever(a.pubmed_index, a.pmc_index)
        reranker = Reranker(a.reranker, device=a.rerank_device)
    t_ready = time.time()
    llm = LLM(url=a.llm_url, max_inflight=a.max_inflight)
    pipe = Pipeline(llm, retriever, reranker, cfg)
    sem = asyncio.Semaphore(a.concurrency)
    rows, traces, failures = {}, {}, {}

    async def one(qid, q):
        async with sem:
            t = time.time()
            try:
                tr = await pipe.verify_frozen(frozen[qid]) if frozen else await pipe.run(qid, q)
                tr["usage"] = usage_summary(llm.ledger, qid)
                tr["started_at"], tr["finished_at"] = t, time.time()
                row = to_submission(tr, submission_id=a.submission_id)
                (out / "traces" / f"{qid}.json").write_text(json.dumps(tr, ensure_ascii=False, indent=1))
                rows[qid], traces[qid] = row, tr
                print(f"[done] {qid} {time.time() - t:.1f}s sentences={len(tr['final'])} refs={len(row['references'])} "
                      f"calls={tr['usage']['calls']} in={tr['usage']['prompt_tokens']} out={tr['usage']['completion_tokens']}",
                      flush=True)
            except Exception as e:
                import traceback
                failures[qid] = f"{type(e).__name__}: {e}"
                if isinstance(e, UnsupportedDraft):
                    failed = dict(e.trace, error=failures[qid], usage=usage_summary(llm.ledger, qid),
                                  started_at=t, finished_at=time.time())
                    folder = out / "failures"
                    folder.mkdir(exist_ok=True)
                    (folder / f"{qid}.json").write_text(json.dumps(failed, ensure_ascii=False, indent=1))
                traceback.print_exc()
                print(f"[fail] {qid}: {e}", flush=True)

    t_batch = time.time()
    await asyncio.gather(*[one(qid, q) for qid, q in questions])
    t_end = time.time()
    await llm.close()
    ordered = [rows[qid] for qid, _ in questions if qid in rows]
    with open(out / "answers.jsonl", "w", encoding="utf-8") as f:
        for r in ordered:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    audit = pilot.audit(ordered) if ordered else {}
    lat = {qid: round(tr["finished_at"] - tr["started_at"], 1) for qid, tr in traces.items()}
    summary = dict(
        questions=len(questions), completed=len(rows), failures=failures, frozen_draft=bool(frozen),
        process_start_to_end_s=round(t_end - T_PROCESS, 1), index_and_reranker_load_s=round(t_ready - t_load, 1),
        batch_wall_s=round(t_end - t_batch, 1), batch_wall_per_question_s=round((t_end - t_batch) / max(1, len(questions)), 1),
        latency_s=lat, latency_mean_s=round(sum(lat.values()) / max(1, len(lat)), 1),
        stage_timings={qid: tr["timings"] for qid, tr in traces.items()},
        usage=usage_summary(llm.ledger), audit=dict(counts=dict(audit.get("counts", {})), warnings=audit.get("warnings", [])),
        cfg=pipe.cfg, concurrency=a.concurrency, llm_url=a.llm_url, provenance=_provenance(),
    )
    (out / "summary.json").write_text(json.dumps(summary, indent=1))
    (out / "ledger.jsonl").write_text("\n".join(json.dumps(r) for r in llm.ledger) + "\n")
    print(json.dumps({k: summary[k] for k in ("questions", "completed", "batch_wall_s", "batch_wall_per_question_s",
                                               "latency_mean_s")}), flush=True)
    return int(bool(compact and len(rows) != len(questions)))


def main():
    ap = argparse.ArgumentParser()
    inputs = ap.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--questions", nargs="+")
    inputs.add_argument("--frozen-traces", nargs="+", help="Verify existing T1/T3 trace JSON files only")
    ap.add_argument("--out", required=True)
    ap.add_argument("--qids", default="")
    ap.add_argument("--concurrency", type=int, default=16)
    ap.add_argument("--max-inflight", type=int, default=384)
    ap.add_argument("--llm-url", default=os.environ.get("SPARK2_LLM_URL", "http://127.0.0.1:31000/v1"))
    ap.add_argument("--pubmed-index", default="data/index/pubmed")
    ap.add_argument("--pmc-index", default="data/index/pmc")
    ap.add_argument("--reranker", default="data/models/medcpt")
    ap.add_argument("--rerank-device", default=os.environ.get("SPARK2_RERANK_DEVICE", "cuda:0"))
    ap.add_argument("--submission-id", default="v2")
    ap.add_argument("--cfg", default="", help="JSON overrides for Pipeline.cfg")
    raise SystemExit(asyncio.run(main_async(ap.parse_args())))


if __name__ == "__main__":
    main()
