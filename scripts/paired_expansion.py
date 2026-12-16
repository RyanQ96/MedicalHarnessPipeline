"""Compare full rewrite and incremental edits from identical frozen S0 checkpoints."""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import evaluate, export, expansion
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness, State


def load_drafts(dirs):
    drafts = {}
    for directory in dirs:
        if (directory / "errors.jsonl").stat().st_size:
            raise ValueError(f"Failed drafts in {directory}")
        for row in evaluate.read_jsonl(directory / "answers.jsonl"):
            qid = row["metadata"]["info_need_id"]
            if qid in drafts:
                raise ValueError(f"Duplicate draft {qid}")
            drafts[qid] = (directory / "traces" / f"{qid}.json", row)
    return drafts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--drafts", nargs="+", required=True, type=Path)
    parser.add_argument("--config", default="configs/w2_expansion.toml")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--leads", type=Path, help="replay search leads from a paired run")
    args = parser.parse_args()
    cfg = load_config(args.config)
    harness = Harness(cfg)
    drafts = load_drafts(args.drafts)
    replay = {r["qid"]: r for r in evaluate.read_jsonl(args.leads)} if args.leads else {}
    args.out.mkdir(parents=True, exist_ok=False)
    arms = ("rewrite", "incremental")
    for arm in arms:
        (args.out / arm / "traces").mkdir(parents=True)
    start = time.time()

    def one(qid):
        path, draft = drafts[qid]
        t = json.loads(path.read_text())
        s = State(**{k: t[k] for k in State.__dataclass_fields__})
        def render():
            return export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])

        if s.qid != qid or render() != draft or not s.answer or export.verbatim_issues(s):
            raise ValueError(f"Invalid checkpoint for {qid}")
        t0 = time.time()
        if args.leads:
            data = replay[qid]
            if (s.question, s.plan) != (data["question"], data["plan"]):
                raise ValueError(f"Stale search leads for {qid}")
            leads, usage = data["leads"], None
        else:
            leads, usage = expansion.expand(harness.llm, s.question, s.plan["queries"], cfg["expansion"])
        s.log("expand", t0, usage, leads=leads, replay=bool(args.leads))
        changed = harness.acquire(s, leads)
        previous, events = s.answer, list(s.events)
        rows = {}
        for arm in arms:
            # Neither composition path mutates the read-only article pool or the selection.
            s.answer, s.events = previous, list(events)
            if changed:
                harness.update(s, incremental=arm == "incremental")
            rows[arm] = render()
            issues = export.verbatim_issues(s)
            if not s.answer or issues or export.audit([rows[arm]])["warnings"]:
                raise ValueError(f"Invalid {arm} output for {qid}")
            trace = dict(vars(s), cost=s.cost(), verbatim_issues=issues)
            (args.out / arm / "traces" / path.name).write_text(json.dumps(trace, ensure_ascii=False))
        print(qid, len(leads), len(s.evidence), len(previous), len(s.answer), flush=True)
        return dict(qid=qid, question=s.question, plan=s.plan, leads=leads), rows

    with ThreadPoolExecutor(cfg["run"]["workers"]) as pool:
        pairs = list(pool.map(one, drafts))
    (args.out / "leads.jsonl").write_text("".join(json.dumps(r) + "\n" for r, _ in pairs))
    for arm in arms:
        dest = args.out / arm
        rows = [rr[arm] for _, rr in pairs]
        (dest / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        (dest / "errors.jsonl").write_text("")
        manifest = dict(config=cfg, arm=arm, drafts=[str(p) for p in args.drafts], n=len(rows),
                        replay=str(args.leads) if args.leads else None, errors=0, git=git_state(),
                        paired_seconds=time.time()-start, audit=export.audit(rows)["counts"])
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
