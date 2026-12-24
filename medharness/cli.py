"""Command line: corpus / index builds, runs, scoring, comparison, branch rollouts, retrieval debugging."""
import argparse
import json
import re
import subprocess
import sys
import time
import tomllib
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import corpus, evaluate, export, index, pilot, policy


def load_config(path):
    """TOML config; `extends = "base.toml"` (relative path) inherits and overrides section by section."""
    with open(path, "rb") as f:
        cfg = tomllib.load(f)
    base = cfg.pop("extends", None)
    if not base:
        return cfg
    merged = load_config(Path(path).parent / base)
    for k, v in cfg.items():
        merged[k] = {**merged[k], **v} if isinstance(v, dict) and isinstance(merged.get(k), dict) else v
    return merged


def load_questions(path, qids=None):
    out = []
    for row in evaluate.read_jsonl(path):
        meta = row.get("metadata", row)
        out.append((meta["info_need_id"], meta["info_need"]))
    return [q for q in out if not qids or q[0] in qids]


def load_plans(path, questions):
    """Replay only planner output. A stale plan would invalidate a paired comparison."""
    rows = evaluate.read_jsonl(path)
    plans = {r["qid"]: r for r in rows}
    if len(plans) != len(rows):
        raise ValueError("Duplicate plan ID")
    for qid, question in questions:
        if qid not in plans or plans[qid]["question"] != question:
            raise ValueError(f"Missing or stale plan for {qid}")
        plan = plans[qid]["plan"]
        if not isinstance(plan, dict) or set(plan) != {"queries", "facets", "min_year"}:
            raise ValueError(f"Unexpected plan fields for {qid}")
        for field, limit in (("queries", 5), ("facets", 6)):
            items = plan[field]
            if (not isinstance(items, list) or len(items) > limit or (field == "queries" and not items)
                    or not all(isinstance(v, str) and v.strip() for v in items)):
                raise ValueError(f"Invalid {field} for {qid}")
        year = plan["min_year"]
        if year is not None and (type(year) is not int or not 1900 < year <= 2030
                                 or not re.search(rf"\b{year}\b", question)):
            raise ValueError(f"Invalid year for {qid}")
    return {qid: plans[qid]["plan"] for qid, _ in questions}


def git_state():
    root = Path(__file__).resolve().parent.parent
    try:
        head = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True).stdout.strip())
        return dict(commit=head, dirty=dirty)
    except OSError:
        return {}


def cmd_run(a):
    from .pipeline import Harness
    cfg = load_config(a.config)
    questions = load_questions(a.questions, a.qids)
    if len({qid for qid, _ in questions}) != len(questions):
        raise ValueError("Duplicate question ID")
    plans = load_plans(a.plans_from, questions) if a.plans_from else {}
    out = Path(a.out or f"runs/{cfg['name']}-{time.strftime('%Y%m%d-%H%M%S')}")
    (out / "traces").mkdir(parents=True, exist_ok=True)
    fast = cfg.get("fast", {}).get("enabled") is True
    fast_start = time.perf_counter() if fast else None
    if fast and plans:
        raise ValueError("fast v1 measures planning, --plans-from is unsupported")
    h = Harness(cfg)
    fast_ready = time.perf_counter() if fast else None
    t0 = time.time()

    def one(q):
        qid, text = q
        try:
            s = h.run(qid, text, plan=plans.get(qid))
            plans[qid] = s.plan
            row = export.render(s, cfg["team_id"], cfg["submission_id"], cfg.get("export", {}).get("citation_field", "record_id"))
            trace = dict(s.to_json(), cost=s.cost(), verbatim_issues=export.verbatim_issues(s))
            (out / "traces" / f"{qid}.json").write_text(json.dumps(trace, indent=1, ensure_ascii=False))
            print(f"{qid}: {len(s.answer)} sentences, {len(row['references'])} refs, {s.cost()['seconds']}s", flush=True)
            if fast:
                summary = s.events[-1]
                if summary["empty"]:
                    return row, dict(qid=qid, error=summary["status"], attempts=summary["attempts"])
            return row, None
        except Exception as e:  # never drop a question: emit an empty row and record the error
            print(f"{qid}: ERROR {e}", flush=True)
            return export.empty_row(qid, text, cfg["team_id"], cfg["submission_id"]), dict(qid=qid, error=repr(e),
                                                                                            tb=traceback.format_exc())

    with ThreadPoolExecutor(cfg.get("run", {}).get("workers", 4)) as ex:
        results = list(ex.map(one, questions))
    if fast:
        fast_end = time.perf_counter()
    with open(out / "answers.jsonl", "w", encoding="utf-8") as f:
        for row, _ in results:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (out / "plans.jsonl").open("w", encoding="utf-8") as f:
        for qid, text in questions:
            if qid in plans:
                f.write(json.dumps(dict(qid=qid, question=text, plan=plans[qid]), ensure_ascii=False) + "\n")
    errors = [e for _, e in results if e]
    with open(out / "errors.jsonl", "w") as f:
        for e in errors:
            f.write(json.dumps(e) + "\n")
    builds = {p: json.loads((Path(cfg["paths"][p]) / "build.json").read_text())
              for p in ("pubmed_index", "pmc_index") if (Path(cfg["paths"].get(p, "")) / "build.json").exists()}
    manifest = dict(config=cfg, config_path=a.config, questions=a.questions, plans_from=a.plans_from,
                    n=len(questions), errors=len(errors),
                    seconds=round(time.time() - t0, 1), started=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
                    git=git_state(), indexes=builds, audit=export.audit([r for r, _ in results])["counts"])
    if fast:
        manifest["fast"] = dict(
            harness_init_seconds=fast_ready - fast_start,
            batch_wall_seconds=fast_end - fast_ready,
            amortized_seconds=(fast_end - fast_ready) / len(questions) if questions else None,
            empty=sum(not r["sentences"] for r, _ in results),
            # Admission and evidence preservation still need independent checks.
            timing_only=True)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"wrote {out} ({len(questions)} questions, {len(errors)} errors, {manifest['seconds']}s)")


def cmd_score(a):
    cfg = load_config(a.judge)
    gold = a.gold or cfg.get("gold", "eval/demo_gold.jsonl")
    r = evaluate.score_run(a.run, cfg, gold, a.workers, a.shared_judgments)
    print(evaluate.render_score(r))
    return r


def cmd_compare(a):
    print(evaluate.compare(a.runs, a.w, a.empty, v2=a.v2))


def cmd_judge_check(a):
    from .strict import positive_control, regression

    cfg = load_config(a.judge)
    gold = {g["qid"]: g for g in evaluate.read_jsonl(a.gold or cfg["gold"])}
    results = regression(evaluate.Judge(cfg), gold, evaluate.read_jsonl(a.cases), a.workers)
    if not results:
        raise ValueError("No regression cases")
    errors = [r for r in results if r["expected"] != r["actual"]]
    print(json.dumps(dict(cases=len(results), passed=len(results) - len(errors), failures=errors), indent=2))
    if a.control_gold:
        judge = evaluate.Judge(cfg)
        controls = evaluate.read_jsonl(a.control_gold)
        if not controls:
            raise ValueError("No positive controls")
        for g in controls:
            result = judge.judge(positive_control(g), g)
            # A credit from another sentence cannot hide an omitted or unsupported finding.
            misses = [n["id"] for i, n in enumerate(g["nuggets"], 1)
                      if not any(c["sentence"] == i and c["supported"] and n["id"] in c["nuggets"]
                                 for c in result["claims"])]
            print(f"{g['qid']}  controls={len(g['nuggets'])}  missing={misses}")
            errors.extend(misses)
    if errors:
        raise SystemExit(1)


def cmd_review(a):
    from .review import build_queue

    paired = evaluate.Judge(load_config(a.pair_v1)) if a.pair_v1 else None
    if paired and paired.version != 1:
        raise ValueError("--pair-v1 needs a v1 judge configuration")
    rows, keys = build_queue(a.runs, a.gold, a.limit, a.seed, paired)
    if not rows:
        raise ValueError("No review items. Check the runs and --gold.")
    # A fresh batch must never overwrite decisions or an earlier private key.
    dest = Path(a.out)
    dest.mkdir(parents=True, exist_ok=False)
    for name, items in (("review.jsonl", rows), ("private_key.jsonl", keys)):
        with (dest / name).open("x", encoding="utf-8") as out:
            for row in items:
                out.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"{len(rows)} items. Only {dest / 'review.jsonl'} is blinded. Keep private_key.jsonl separate.")


def cmd_memory(a):
    from .evidence_memory import from_trace

    traces = sorted((Path(a.run) / "traces").glob("*.json"))
    if not traces:
        raise ValueError("No run traces found")
    with Path(a.out).open("x", encoding="utf-8") as out:
        for trace in traces:
            memory = from_trace(json.loads(trace.read_text()))
            out.write(json.dumps(memory, ensure_ascii=False) + "\n")
            rounds = memory["rounds"][1:]
            dropped = sum(len(r["dropped"]) for r in rounds)
            visible = sum(len(set(r["dropped"]) & set(r["selected"])) for r in rounds)
            print(f"{memory['qid']}  revisions={len(rounds)}  dropped={dropped}  still_in_input={visible}")


def cmd_audit(a):
    print(json.dumps(export.audit(evaluate.read_jsonl(a.path)), indent=1))


def cmd_diagnose(a):
    from .diagnose import diagnose

    for item in diagnose(a.run, a.gold):
        print(json.dumps(item, ensure_ascii=False))


def cmd_recall(a):
    print(evaluate.recall_report(a.run, a.gold, a.pubmed_index))


def cmd_branch(a):
    """Counterfactual branch rollouts -> pilot `gains` rows (cost unit: 1k LLM tokens)."""
    from .pipeline import Harness
    cfg, jcfg = load_config(a.config), load_config(a.judge)
    a.gold = a.gold or jcfg.get("gold", "eval/demo_gold.jsonl")
    gold = {g["qid"]: g for g in evaluate.read_jsonl(a.gold)}
    h, judge = Harness(cfg), evaluate.Judge(jcfg)
    out = Path(a.out or f"runs/branch-{cfg['name']}-{time.strftime('%Y%m%d-%H%M%S')}")
    out.mkdir(parents=True, exist_ok=True)
    started = time.strftime("%Y-%m-%dT%H:%M:%S")
    rows = []
    for qid, text in load_questions(a.questions, a.qids):
        if qid not in gold:
            continue
        base = policy.checkpoint(h, qid, text)
        sh = policy.state_hash(base)
        for act, s, dcost in policy.rollouts(h, base):
            ans = export.render(s, cfg["team_id"], cfg["submission_id"], cfg.get("export", {}).get("citation_field", "record_id"))
            j = judge.judge(ans, gold[qid])
            name = act["kind"] if act["kind"] == "STOP" else f"{act['kind']}:{act['target']}"
            rows.append(dict(q=qid, state=sh, seed=cfg["llm"].get("seed", 0), action=name,
                             cost=round((dcost["prompt_tokens"] + dcost["completion_tokens"]) / 1000, 3),
                             **j["counts"], answer=ans))
            print(f"{qid} {name}: {j['counts']}", flush=True)
    with open(out / "branches.jsonl", "w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    gains = pilot.gains(rows, 1, [0.5], a.penalty)
    (out / "gains.json").write_text(json.dumps(gains, indent=1))
    (out / "manifest.json").write_text(json.dumps(dict(config=cfg, config_path=a.config, judge=jcfg, gold=a.gold,
                                                       questions=a.questions, qids=a.qids, penalty=a.penalty,
                                                       started=started, git=git_state()), indent=1))
    for p in gains["pairs"]:
        print(f"{p['q']} {p['action']}: dGNF1 {p['delta_gnf1']:+.3f} dCCA {p['delta_cca']:+.3f} "
              f"dCost {p['delta_cost']:+.2f}k tok net@.5 {p['net_gain']['0.5']:+.3f}")
    print(f"wrote {out}")


def cmd_search(a):
    ix = index.pmc(a.index) if a.pmc else index.pubmed(a.index)
    for h in ix.search(a.query, a.k):
        title = h.get("title") or f"{h.get('pmcid')} [{h.get('section')}]"
        body = (h.get("abstract") or h.get("text") or "")[:200]
        print(f"{h['score']:.2f}\t{h.get('pmid')}\t{h.get('year', '')}\t{title[:100]}\n\t{body}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="medharness", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("corpus", help="parse raw XML into JSONL.gz records")
    c.add_argument("source", choices=["pubmed", "pmc"])
    c.add_argument("--workers", type=int, default=64)
    i = sub.add_parser("index", help="build a BM25 index from parsed records")
    i.add_argument("source", choices=["pubmed", "pmc"])
    i.add_argument("--threads", type=int, default=32)
    r = sub.add_parser("run", help="answer questions with a config; writes runs/<name>-<time>/")
    r.add_argument("--config", required=True)
    r.add_argument("--questions", required=True)
    r.add_argument("--qids", nargs="*")
    r.add_argument("--out")
    r.add_argument("--plans-from", help="replay plans.jsonl from a baseline to isolate downstream changes")
    s = sub.add_parser("score", help="proxy-score a run against gold nuggets with a judge LLM")
    s.add_argument("run")
    s.add_argument("--judge", default="configs/judge.toml")
    s.add_argument("--shared-judgments", help="reuse exact answer, gold and protocol decisions across arms")
    s.add_argument("--gold", help="defaults to judge config or eval/demo_gold.jsonl")
    s.add_argument("--workers", type=int, default=6)
    m = sub.add_parser("compare", help="per-question proxy T2QS across scored runs")
    m.add_argument("runs", nargs="+")
    m.add_argument("--v2", action="store_true", help="read score_v2.json and require a common rubric")
    m.add_argument("--w", type=float, default=0.5)
    m.add_argument("--empty", type=int, choices=(0, 1), default=1)
    check = sub.add_parser("judge-check", help="replay targeted v2 match regressions, not calibration")
    check.add_argument("--judge", default="configs/judge_v2.toml")
    check.add_argument("--cases", default="eval/judge_v2_cases.jsonl")
    check.add_argument("--gold")
    check.add_argument("--workers", type=int, default=6)
    check.add_argument("--control-gold", help="also replay traced reference facts with their own excerpts")
    check.set_defaults(cmd="judge_check")
    review = sub.add_parser("review", help="blinded sample from v2 judgments, with a separate private key")
    review.add_argument("runs", nargs="+")
    review.add_argument("--out", required=True, help="new directory for this batch")
    review.add_argument("--gold", default="eval/demo_gold_v2.jsonl")
    review.add_argument("--limit", type=int, default=12)
    review.add_argument("--seed", type=int, default=0)
    review.add_argument("--pair-v1", metavar="CONFIG", help="call v1 on the same v2 claims before sampling")
    memory = sub.add_parser("memory", help="reconstruct selections and citations from existing traces")
    memory.add_argument("run")
    memory.add_argument("--out", required=True, help="new output JSONL file")
    u = sub.add_parser("audit", help="structural checks of a submission JSONL")
    u.add_argument("path")
    diag = sub.add_parser("diagnose", help="trace evidence and matching losses after v2 scoring (JSONL)")
    diag.add_argument("run")
    diag.add_argument("--gold", required=True)
    rc = sub.add_parser("recall", help="where gold articles are lost; whether actions bring new evidence")
    rc.add_argument("run")
    rc.add_argument("--gold", default="eval/demo_gold.jsonl")
    rc.add_argument("--pubmed-index", default="data/index/pubmed", help="for the in-corpus check; '' to skip")
    b = sub.add_parser("branch", help="counterfactual action rollouts + gains")
    b.add_argument("--config", required=True)
    b.add_argument("--questions", required=True)
    b.add_argument("--judge", default="configs/judge.toml")
    b.add_argument("--gold", help="defaults to judge config or eval/demo_gold.jsonl")
    b.add_argument("--qids", nargs="*")
    b.add_argument("--penalty", type=float, default=0.0, help="utility per 1k tokens")
    b.add_argument("--out")
    q = sub.add_parser("search", help="debug BM25 retrieval")
    q.add_argument("query")
    q.add_argument("--pmc", action="store_true")
    q.add_argument("--index")
    q.add_argument("-k", type=int, default=10)
    a = p.parse_args(argv)
    if a.cmd == "corpus":
        (corpus.build_pubmed if a.source == "pubmed" else corpus.build_pmc)(
            f"data/raw/{a.source}", f"data/corpus/{a.source}", a.workers)
    elif a.cmd == "index":
        if a.source == "pubmed":
            index.build_pubmed_index("data/corpus/pubmed", "data/index/pubmed", threads=a.threads)
        else:
            index.build_pmc_index("data/corpus/pmc", "data/index/pmc", threads=a.threads)
    elif a.cmd == "search":
        a.index = a.index or ("data/index/pmc" if a.pmc else "data/index/pubmed")
        cmd_search(a)
    else:
        globals()[f"cmd_{a.cmd}"](a)


if __name__ == "__main__":
    sys.exit(main())
