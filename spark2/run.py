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
    from .pipeline import FailedSynthesis, Pipeline, to_submission
    from .search import Reranker, Retriever

    out = Path(a.out)
    (out / "traces").mkdir(parents=True, exist_ok=True)
    questions = load_questions(a.questions, a.qids.split(",") if a.qids else None)
    t_load = time.time()
    retriever = Retriever(a.pubmed_index, a.pmc_index)
    reranker = Reranker(a.reranker, device=a.rerank_device)
    t_ready = time.time()
    llm = LLM(url=a.llm_url, max_inflight=a.max_inflight)
    cfg = json.loads(a.cfg) if a.cfg else {}
    pipe = Pipeline(llm, retriever, reranker, cfg)
    sem = asyncio.Semaphore(a.concurrency)
    rows, traces, failures = {}, {}, {}

    async def one(qid, q):
        async with sem:
            t = time.time()
            tr = None
            path = out / "traces" / f"{qid}.json"
            try:
                tr = await pipe.run(qid, q)
                tr["usage"] = usage_summary(llm.ledger, qid)
                tr["started_at"], tr["finished_at"] = t, time.time()
                row = to_submission(tr, submission_id=a.submission_id)
                path.write_text(json.dumps(tr, ensure_ascii=False, indent=1))
                rows[qid], traces[qid] = row, tr
                print(f"[done] {qid} {time.time() - t:.1f}s sentences={len(tr['final'])} refs={len(row['references'])} "
                      f"calls={tr['usage']['calls']} in={tr['usage']['prompt_tokens']} out={tr['usage']['completion_tokens']}",
                      flush=True)
            except Exception as e:
                import traceback
                failures[qid] = f"{type(e).__name__}: {e}"
                if pipe.anchored:
                    failed = e.trace if isinstance(e, FailedSynthesis) else tr
                    if failed is None:
                        failed = dict(qid=qid, question=q, cfg=pipe.cfg)
                    failed.setdefault("failure", failures[qid])
                    failed.update(final=[], usage=usage_summary(llm.ledger, qid),
                                  started_at=t, finished_at=time.time())
                    path.write_text(json.dumps(failed, ensure_ascii=False, indent=1))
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
        questions=len(questions), completed=len(rows), failures=failures,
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", nargs="+", required=True)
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
    asyncio.run(main_async(ap.parse_args()))


if __name__ == "__main__":
    main()
