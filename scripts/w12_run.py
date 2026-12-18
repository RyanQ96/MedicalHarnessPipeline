"""Run a W11 control once and share the exact upstream trace across W12 variants."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import export
from medharness.cli import git_state, load_config
from medharness.llm import LLM
from medharness.pipeline import Harness, State
from scripts.w9_run import questions

ARMS = "ARFTG"


def save(out, state, config):
    if export.verbatim_issues(state):
        raise ValueError(f"Non-verbatim citation for {state.qid}")
    t = dict(state.to_json(), cost=state.cost(), verbatim_issues=[])
    (out / "traces" / f"{state.qid}.json").write_text(json.dumps(t, ensure_ascii=False))
    return export.render(state, config["team_id"], config["submission_id"], config["export"]["citation_field"])


def load_control(path, qid, query):
    t = json.loads((path / "traces" / f"{qid}.json").read_text())
    if t["qid"] != qid or t["question"] != query:
        raise ValueError("Mismatched baseline")
    return State(**{k: t[k] for k in State.__dataclass_fields__})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["control", "variants"])
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=4)
    args = p.parse_args()
    inputs = questions(args.questions)
    fingerprint = hashlib.sha256(args.questions.read_bytes()).hexdigest()
    cfg = load_config("configs/w11_candidate.toml")
    revision = git_state()
    control = args.stage == "control"
    arms = "A" if control else ARMS[1:]
    if control:
        h = Harness(cfg)
    else:
        from medharness import scope_synthesis as synth
        manifest = json.loads((args.out / "A/manifest.json").read_text())
        if manifest["inputs"] != fingerprint or manifest["config"] != cfg:
            raise ValueError("Different questions or control config")
        h = SimpleNamespace(cfg=cfg, llm=LLM(**cfg["llm"]), spans_of=Harness.spans_of)
    for arm in arms:
        (args.out / arm / "traces").mkdir(parents=True, exist_ok=False)

    def one(item):
        qid, query = item
        if control:
            rows = {"A": save(args.out / "A", h.run(qid, query), cfg)}
        else:
            s = load_control(args.out / "A", qid, query)
            shared = synth.prepare(h, s)
            rows = {}
            for arm in arms:
                branch = copy(s)
                branch.events = list(s.events)
                branch.answer = deepcopy(s.answer)
                branch.evidence = list(s.evidence)
                synth.finish(h, branch, shared, arm)
                rows[arm] = save(args.out / arm, branch, cfg)
        print("saved", qid, flush=True)
        return rows

    with ThreadPoolExecutor(args.workers) as pool:
        result = list(pool.map(one, inputs))
    for k in arms:
        d = args.out / k
        m = dict(config=cfg, arm=k, n=len(inputs), errors=[], inputs=fingerprint, git=revision)
        (d / "manifest.json").write_text(json.dumps(m, indent=2))
        (d / "answers.jsonl").write_text("".join(json.dumps(r[k], ensure_ascii=False)+"\n" for r in result))


if __name__ == "__main__":
    main()
