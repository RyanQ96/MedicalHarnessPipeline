"""Run study extraction and revision from a verified W2 retrieval checkpoint."""
import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import evaluate, export, study_reader
from medharness.cli import git_state, load_config
from medharness.llm import LLM
from medharness.pipeline import Harness, State


def checkpoint(qid, draft, acquired, row, cfg):
    """Discard all post-selection W2 writer decisions and preserve exact draft provenance."""
    if draft["qid"] != qid or acquired["qid"] != qid or draft["question"] != acquired["question"]:
        raise ValueError(f"Different question for {qid}")
    n = len(draft["events"])
    if draft["events"] != acquired["events"][:n] or draft["plan"] != acquired["plan"]:
        raise ValueError(f"Changed retrieval checkpoint for {qid}")
    s = State(**{k: acquired[k] for k in State.__dataclass_fields__})
    s.answer = draft["answer"]
    boundary = next(i for i in reversed(range(len(s.events))) if s.events[i]["stage"] == "select")
    if boundary < n or s.evidence != s.events[boundary]["spans"]:
        raise ValueError(f"Missing second selection for {qid}")
    s.events = s.events[:boundary + 1]
    if (not s.answer or export.verbatim_issues(s) or
            export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"]) != row):
        raise ValueError(f"Invalid draft for {qid}")
    return s


def cache_key(s, cfg):
    source = hashlib.sha256(Path(study_reader.__file__).read_bytes()).hexdigest()
    return evaluate.digest([source, cfg["study_reader"], cfg["llm"], s.question, s.events, s.evidence, s.docs])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", action="append", nargs=2, type=Path, required=True, metavar=("DRAFT", "HYBRID"))
    parser.add_argument("--bank", type=Path)
    parser.add_argument("--config", default="configs/w3_adaptive.toml")
    parser.add_argument("--workers", default=6, type=int)
    parser.add_argument("--out", type=Path, help="Omit to extract the findings only")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--from-proposal", type=Path, help="Verify an exact previously composed alternative")
    mode.add_argument("--proposal-only", action="store_true", help="Save the alternative before reconciliation")
    mode.add_argument("--without-reader", action="store_true", help="Reconcile the existing W2 full rewrite directly")
    args = parser.parse_args()
    if args.without_reader and not args.out:
        parser.error("--without-reader requires --out")
    if not args.without_reader and not args.bank:
        parser.error("Reader runs require --bank")
    cfg = load_config(args.config)
    if not args.without_reader and not cfg.get("study_reader"):
        parser.error("Specify --without-reader to check an existing full rewrite without reading papers")
    if cfg.get("registry"):
        parser.error("Registration search requires the PubMed index. Use medharness run --config " + args.config)
    h = Harness.__new__(Harness)
    h.llm, h.cfg = LLM(**cfg["llm"]), cfg
    if args.bank:
        args.bank.mkdir(parents=True, exist_ok=True)
    if args.out:
        (args.out / "traces").mkdir(parents=True, exist_ok=False)
    work = {}
    for draft, acquired in args.pair:
        for row in evaluate.read_jsonl(draft / "answers.jsonl"):
            qid = row["metadata"]["info_need_id"]
            if qid in work:
                raise ValueError(f"Duplicate ID {qid}")
            work[qid] = (draft, acquired, row)

    def read_bank(qid, s):
        path, key = args.bank / f"{qid}.json", cache_key(s, cfg)
        if path.exists():
            bank = json.loads(path.read_text())
            if bank["input_hash"] != key or bank["qid"] != qid:
                raise ValueError(f"Changed study reader or inputs for {qid}")
        else:
            bank = dict(input_hash=key, qid=qid, **study_reader.read(h, s, cfg["study_reader"]))
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(bank, ensure_ascii=False))
            tmp.replace(path)
        print(qid, len(bank["calls"]), "papers", len(bank["findings"]), "results",
              sum(bool(c["error"]) for c in bank["calls"]), "errors", flush=True)
        return bank

    def one(qid):
        draft, acquired, row = work[qid]
        before, after = [json.loads((p / "traces" / f"{qid}.json").read_text()) for p in (draft, acquired)]
        s = checkpoint(qid, before, after, row, cfg)
        bank = None if args.without_reader else read_bank(qid, s)
        if not args.out:
            return
        from medharness import adaptive
        if args.without_reader:
            prior = s.answer
            s = State(**{k: after[k] for k in State.__dataclass_fields__})
            event = next(e for e in reversed(s.events) if e["stage"] == "compose")
            if ("changes" in event or not s.answer or export.verbatim_issues(s)
                    or not {i for a in prior + s.answer for i in a["spans"]}.issubset(s.evidence)):
                raise ValueError(f"Expected a full rewrite on the same evidence for {qid}")
            adaptive.reconcile(h, s, prior)
        elif args.from_proposal:
            proposal = json.loads((args.from_proposal / "traces" / f"{qid}.json").read_text())
            prior = s.answer
            events = proposal["events"]
            memory = next(e for e in events if e["stage"] == "study_memory")
            prior_memory = [{k: v for k, v in f.items() if k not in {"study_id", "duplicate_of"}}
                            for f in memory["findings"]]
            if (events[:len(s.events)] != s.events or proposal["qid"] != qid
                    or proposal["docs"] != s.docs or proposal["question"] != s.question
                    or prior_memory != bank["findings"]):
                raise ValueError(f"Incompatible proposal {qid}")
            s = State(**{k: proposal[k] for k in State.__dataclass_fields__})
            if (not s.answer or export.verbatim_issues(s)
                    or not {i for a in prior + s.answer for i in a["spans"]}.issubset(s.evidence)):
                raise ValueError(f"Unanchored proposal {qid}")
            adaptive.reconcile(h, s, prior)
        elif args.proposal_only:
            adaptive.propose(h, s, bank)
        else:
            adaptive.update(h, s, bank)
        result = export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
        if not s.answer or export.verbatim_issues(s) or export.audit([result])["warnings"]:
            raise ValueError(f"Invalid export for {qid}")
        trace = dict(vars(s), cost=s.cost(), verbatim_issues=[])
        (args.out / "traces" / f"{qid}.json").write_text(json.dumps(trace, ensure_ascii=False))
        return result

    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(one, work))
    if args.out:
        (args.out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        (args.out / "errors.jsonl").write_text("")
        manifest = dict(config=cfg, bank=args.bank, pairs=args.pair, proposal=args.from_proposal,
                        without_reader=args.without_reader,
                        proposal_only=args.proposal_only, n=len(rows), git=git_state(),
                        audit=export.audit(rows)["counts"])
        (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))


if __name__ == "__main__":
    main()
