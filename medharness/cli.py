"""Command line: corpus / index builds, runs, scoring, comparison, branch rollouts, retrieval debugging."""
import argparse
import json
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
    out = Path(a.out or f"runs/{cfg['name']}-{time.strftime('%Y%m%d-%H%M%S')}")
    (out / "traces").mkdir(parents=True, exist_ok=True)
    h = Harness(cfg)
    t0 = time.time()

    def one(q):
        qid, text = q
        try:
            s = h.run(qid, text)
            row = export.render(s, cfg["team_id"], cfg["submission_id"], cfg.get("export", {}).get("citation_field", "record_id"))
            trace = dict(s.to_json(), cost=s.cost(), verbatim_issues=export.verbatim_issues(s))
            (out / "traces" / f"{qid}.json").write_text(json.dumps(trace, indent=1, ensure_ascii=False))
            print(f"{qid}: {len(s.answer)} sentences, {len(row['references'])} refs, {s.cost()['seconds']}s", flush=True)
            return row, None
        except Exception as e:  # never drop a question: emit an empty row and record the error
            print(f"{qid}: ERROR {e}", flush=True)
            return export.empty_row(qid, text, cfg["team_id"], cfg["submission_id"]), dict(qid=qid, error=repr(e),
                                                                                            tb=traceback.format_exc())

    with ThreadPoolExecutor(cfg.get("run", {}).get("workers", 4)) as ex:
        results = list(ex.map(one, questions))
    with open(out / "answers.jsonl", "w", encoding="utf-8") as f:
        for row, _ in results:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    errors = [e for _, e in results if e]
    with open(out / "errors.jsonl", "w") as f:
        for e in errors:
            f.write(json.dumps(e) + "\n")
    builds = {p: json.loads((Path(cfg["paths"][p]) / "build.json").read_text())
              for p in ("pubmed_index", "pmc_index") if (Path(cfg["paths"].get(p, "")) / "build.json").exists()}
    manifest = dict(config=cfg, config_path=a.config, questions=a.questions, n=len(questions), errors=len(errors),
                    seconds=round(time.time() - t0, 1), started=time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0)),
                    git=git_state(), indexes=builds, audit=export.audit([r for r, _ in results])["counts"])
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"wrote {out} ({len(questions)} questions, {len(errors)} errors, {manifest['seconds']}s)")


def cmd_score(a):
    r = evaluate.score_run(a.run, load_config(a.judge), a.gold, a.workers)
    print((Path(a.run) / "score.md").read_text())
    return r


def cmd_compare(a):
    print(evaluate.compare(a.runs, a.w, a.empty))


def cmd_audit(a):
    print(json.dumps(export.audit(evaluate.read_jsonl(a.path)), indent=1))


def cmd_recall(a):
    print(evaluate.recall_report(a.run, a.gold, a.pubmed_index))


def cmd_branch(a):
    """Counterfactual branch rollouts -> pilot `gains` rows (cost unit: 1k LLM tokens)."""
    from .pipeline import Harness
    cfg, jcfg = load_config(a.config), load_config(a.judge)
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
    s = sub.add_parser("score", help="proxy-score a run against gold nuggets with a judge LLM")
    s.add_argument("run")
    s.add_argument("--judge", default="configs/judge.toml")
    s.add_argument("--gold", default="eval/demo_gold.jsonl")
    s.add_argument("--workers", type=int, default=6)
    m = sub.add_parser("compare", help="per-question proxy T2QS across scored runs")
    m.add_argument("runs", nargs="+")
    m.add_argument("--w", type=float, default=0.5)
    m.add_argument("--empty", type=int, choices=(0, 1), default=1)
    u = sub.add_parser("audit", help="structural checks of a submission JSONL")
    u.add_argument("path")
    rc = sub.add_parser("recall", help="where gold articles are lost; whether actions bring new evidence")
    rc.add_argument("run")
    rc.add_argument("--gold", default="eval/demo_gold.jsonl")
    rc.add_argument("--pubmed-index", default="data/index/pubmed", help="for the in-corpus check; '' to skip")
    b = sub.add_parser("branch", help="counterfactual action rollouts + gains")
    b.add_argument("--config", required=True)
    b.add_argument("--questions", required=True)
    b.add_argument("--judge", default="configs/judge.toml")
    b.add_argument("--gold", default="eval/demo_gold.jsonl")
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
