"""Replay focused acquisition from exact paired drafts and hybrid retrieval, without gold inputs."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import evaluate, export, focus
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness
from paired_studies import checkpoint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", action="append", nargs=2, type=Path, required=True, metavar=("DRAFT", "HYBRID"))
    parser.add_argument("--config", default="configs/w4_focus.toml")
    parser.add_argument("--workers", default=6, type=int)
    parser.add_argument("--questions", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cfg = load_config(args.config)
    # Both neural rankers have already run in the common prefix.
    h = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    work = {}
    subset = None
    if args.questions:
        subset = {r["info_need_id"]: r["info_need"] for r in evaluate.read_jsonl(args.questions)}
    for draft, acquired in args.pair:
        for row in evaluate.read_jsonl(draft / "answers.jsonl"):
            qid = row["metadata"]["info_need_id"]
            if subset is not None and qid not in subset:
                continue
            if qid in work:
                raise ValueError(f"Duplicate ID {qid}")
            work[qid] = draft, acquired, row
    if not work or (subset is not None and work.keys() != subset.keys()):
        raise ValueError("Missing checkpoints")
    (args.out / "traces").mkdir(parents=True, exist_ok=False)

    def one(qid):
        draft, acquired, row = work[qid]
        before, after = [json.loads((p / "traces" / f"{qid}.json").read_text()) for p in (draft, acquired)]
        s = checkpoint(qid, before, after, row, cfg)
        if subset is not None and subset[qid] != s.question:
            raise ValueError(f"Question changed for {qid}")
        focus.update(h, s)
        answer = export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
        if not s.answer or export.verbatim_issues(s) or export.audit([answer])["warnings"]:
            raise ValueError(f"Invalid export for {qid}")
        trace = dict(vars(s), cost=s.cost(), verbatim_issues=[])
        (args.out / "traces" / f"{qid}.json").write_text(json.dumps(trace, ensure_ascii=False))
        route = next(e for e in s.events if e["stage"] == "route")
        print(qid, route["kind"], len(s.answer), s.events[-1].get("kept_previous"), flush=True)
        return answer

    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(one, work))
    (args.out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (args.out / "errors.jsonl").write_text("")
    manifest = dict(config=cfg, pairs=args.pair, n=len(rows), git=git_state(),
                    audit=export.audit(rows)["counts"])
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))


if __name__ == "__main__":
    main()
