"""Matched W12 candidate and S1 runs branching immediately after first composition."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
import hashlib
import json
from pathlib import Path

from medharness import report_reader, study_binding
from medharness.cli import git_state, load_config
from medharness.llm import LLM
from medharness.pipeline import Harness
from scripts.w12_run import questions, save


def preflight(cfg):
    verifier = LLM(**cfg["verifier"])
    for count, expected in [(32, True), (210, False)]:
        result, _, error = study_binding.ask(
            verifier, study_binding._VERIFY, dict(claim=f"The study enrolled {count} adults.",
            evidence=["Methods: This study enrolled 32 adults."]), report_reader._CHECK_SCHEMA, 1536)
        if error or result.get("supported") is not expected:
            raise RuntimeError(f"Verifier preflight failed: {error or result}")


def checked_save(path, s, config):
    for event in s.events:
        err = str(event.get("error", "")).lower()
        if any(k in err for k in ("llm request", "connection", "timed out", "http error")):
            raise RuntimeError(f"Transport error in {s.qid}")
    return save(path, s, config)


def batch(args, inputs, configs, one):
    revision = git_state()
    fingerprint = hashlib.sha256(args.questions.read_bytes()).hexdigest()
    for k in configs:
        (args.out / k / "traces").mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(args.workers) as pool:
        result = list(pool.map(one, inputs))
    for k, cfg in configs.items():
        d = args.out / k
        m = dict(config=cfg, arm=k, n=len(inputs), errors=[], inputs=fingerprint, git=revision)
        (d / "manifest.json").write_text(json.dumps(m, indent=2))
        (d / "answers.jsonl").write_text("".join(json.dumps(r[k], ensure_ascii=False)+"\n" for r in result))


def arguments():
    p = argparse.ArgumentParser()
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=5)
    return p.parse_args()


def main():
    args = arguments()
    cfg = load_config("configs/w12_candidate.toml")
    preflight(cfg)
    baseline = Harness(cfg)
    legacy = copy(baseline)
    legacy.cfg = dict(cfg, policy=dict(cfg["policy"], name="s1", max_rounds=2))
    paths = dict(A=baseline, B=legacy)

    def one(item):
        draft = baseline.draft(*item)
        rows = {}
        for k, harness in paths.items():
            state = harness.finish_initial(*harness.from_draft(deepcopy(draft)))
            rows[k] = checked_save(args.out / k, state, harness.cfg)
            print("saved", k, state.qid, flush=True)
        return rows

    batch(args, questions(args.questions), {k: h.cfg for k, h in paths.items()}, one)


if __name__ == "__main__":
    main()
