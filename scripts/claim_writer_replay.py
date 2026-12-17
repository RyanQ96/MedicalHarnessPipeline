"""Replay six frozen Demo Writer windows with W6. Run as python -m scripts.claim_writer_replay."""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import adaptive, focus
from medharness.cli import git_state, load_config, load_questions
from medharness.pipeline import Harness
from scripts.oracle_experiment import save, window, window_hash


def checkpoint(base, qid, question):
    trace = json.loads((base / "traces" / f"{qid}.json").read_text())
    if (trace["qid"], trace["question"]) != (qid, question):
        raise ValueError(f"Stale Demo checkpoint for {qid}")
    events = trace["events"]
    route, = [i for i, e in enumerate(events) if e["stage"] == "route"]
    kind = events[route]["kind"]
    last = max(i for i, e in enumerate(events) if e["stage"] == "select")
    if (kind not in focus.GUIDES or kind == "focused" or route >= last
            or events[last + 1]["stage"] != "focus_write"):
        raise ValueError(f"Expected a final focus Writer window for {qid}")
    # Final evidence may also contain draft citations retained for verification.
    selected = events[last]
    lines = [trace["spans"][sid] for sid in selected["spans"]]
    docs = {sp["key"]: trace["docs"][sp["key"]] for sp in lines}
    s = window(qid, question, trace["plan"], docs, lines)
    if s.evidence != selected["spans"] or list(docs) != selected["pool"] or s.events[0]["chars"] != selected["chars"]:
        raise ValueError(f"Changed Writer window for {qid}")
    return kind, s


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, default=Path("data/w4/e2e"))
    p.add_argument("--config", default="configs/w6_claims.toml")
    p.add_argument("--out", type=Path, default=Path("data/w6/writer"))
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    questions = load_questions("eval/demo_questions.jsonl")
    if len(questions) != 6 or len(dict(questions)) != 6:
        raise ValueError("Expected six distinct Demo questions")
    prepared = [checkpoint(args.base, qid, text) for qid, text in questions]
    windows = {s.qid: dict(kind=kind, digest=window_hash(kind, s)) for kind, s in prepared}
    cfg = load_config(args.config)
    h = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    args.out.mkdir(parents=True, exist_ok=False)
    start = time.monotonic()

    def one(pair):
        kind, s = pair
        s.answer = focus.compose(h, s, kind, cfg["focus"])
        if not s.answer:
            raise ValueError(f"Empty Writer output for {s.qid}")
        h.verify(s)
        adaptive.reconcile(h, s, [], preserve_order=True, limit=cfg["focus"]["max_sentences"])
        print(s.qid, kind, len(s.answer), flush=True)
        return s

    with ThreadPoolExecutor(args.workers) as pool:
        states = list(pool.map(one, prepared))
    save(args.out.parent, args.out.name, states, cfg)
    manifest = dict(config=cfg, config_path=args.config, base=str(args.base), windows=windows, git=git_state(),
                    workers=args.workers, n=len(states), errors=0, seconds=round(time.monotonic() - start, 2))
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (args.out / "errors.jsonl").write_text("")


if __name__ == "__main__":
    main()
