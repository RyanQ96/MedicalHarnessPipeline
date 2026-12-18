"""W11 nested paired interventions. Only a question file is accepted as input."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
import hashlib
import json
from pathlib import Path

from medharness import export, study_binding
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness
from scripts.w9_run import questions

ARMS = "ABGD"


def configs():
    a = load_config("configs/w10_candidate.toml")
    d = load_config("configs/w11_candidate.toml")
    if d != dict(a, name=d["name"], study_binding=d["study_binding"]):
        raise ValueError("Unpaired candidate")
    return {k: dict(d if k != "A" else a, name="w11-" + k) for k in ARMS}


def paired(models, qid, question):
    state = models["A"].run(qid, question)
    states = {"A": state}
    for k, step in zip("BGD", (study_binding.supplement, study_binding.bind, study_binding.correct), strict=True):
        state = deepcopy(state)
        step(models[k], state)
        states[k] = state
    return states


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    inputs = questions(args.questions)
    cfg = configs()
    args.out.mkdir(parents=True, exist_ok=False)
    shared = Harness(cfg["A"])
    models = {}
    for k in ARMS:
        (args.out / k / "traces").mkdir(parents=True)
        models[k] = copy(shared)
        models[k].cfg = cfg[k]

    def one(item):
        qid, query = item
        states = paired(models, qid, query)
        rows = {}
        for k, state in states.items():
            config = cfg[k]
            if export.verbatim_issues(state):
                raise ValueError(f"Non-verbatim citation for {qid}/{k}")
            trace = dict(state.to_json(), cost=state.cost(), verbatim_issues=[])
            (args.out / k / "traces" / f"{qid}.json").write_text(json.dumps(trace, ensure_ascii=False))
            rows[k] = export.render(state, config["team_id"], config["submission_id"],
                                    config["export"]["citation_field"])
        print("saved", qid, flush=True)
        return rows

    with ThreadPoolExecutor(args.workers) as executor:
        complete_rows = list(executor.map(one, inputs))
    revision = git_state()
    for key, config in cfg.items():
        path = args.out / key
        manifest = dict(config=config, steps=ARMS[:ARMS.index(key)+1], n=len(inputs), errors=[], git=revision,
                        inputs=hashlib.sha256(args.questions.read_bytes()).hexdigest())
        (path / "manifest.json").write_text(json.dumps(manifest, indent=2))
        (path / "answers.jsonl").write_text("".join(json.dumps(r[key], ensure_ascii=False) + "\n"
                                                    for r in complete_rows))


if __name__ == "__main__":
    main()
