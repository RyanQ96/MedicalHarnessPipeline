"""One prospective run sharing all pre-window decisions and identical rereads."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
import hashlib
import json
from pathlib import Path

from medharness import adaptive, export, focus, relevance, report_reader
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness
from scripts.w9_run import questions

ARMS = "AWBD"


def configs():
    a = load_config("configs/w8_study.toml")
    w = load_config("configs/w9_candidate.toml")
    d = load_config("configs/w10_candidate.toml")
    if d != dict(a, name=d["name"], report_reader=d["report_reader"]):
        raise ValueError("Unpaired candidate")
    b = dict(d, report_reader=dict(d["report_reader"], relevance=False))
    return {k: dict(cfg, name="w10-" + k) for k, cfg in zip(ARMS, (a, w, b, d), strict=True)}


def complete(h, s, window):
    retained = focus.open_window(h, s, window)
    return h.finalize(focus.synthesize(h, s, window, retained))


def reread(models, original):
    """No final answer from W9 is visible. B and D reuse common report reads and verdicts."""
    b, d = models["B"], models["D"]
    keys = report_reader.slate(original)
    if not keys:
        return original, original
    variant = deepcopy(original)
    proposed = relevance.select(variant, keys)
    shared = report_reader.read(b, original, list(dict.fromkeys(keys + proposed)))
    base = report_reader.merge(b, deepcopy(original), keys, shared)
    if keys == proposed:
        variant.events.extend(base.events[len(original.events):])
        variant.answer, variant.spans, variant.evidence = base.answer, base.spans, base.evidence
    else:
        report_reader.merge(d, variant, proposed, shared)
    return base, variant


def paired(models, qid, question):
    h = models["A"]
    state, acquired = h.initial(qid, question)
    window = focus.prepare_window(h, state) if acquired else None
    if window is None:
        if acquired:
            adaptive.update(h, state)
        baseline = w9 = h.finalize(state)
    else:
        comparison = deepcopy(state)
        baseline = complete(h, state, window)
        w9 = complete(models["W"], comparison, window)
    b, d = reread(models, baseline)
    return dict(A=baseline, W=w9, B=b, D=d)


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
        manifest = dict(config=config, n=len(inputs), errors=[], git=revision,
                        inputs=hashlib.sha256(args.questions.read_bytes()).hexdigest())
        (path / "manifest.json").write_text(json.dumps(manifest, indent=2))
        (path / "answers.jsonl").write_text("".join(json.dumps(r[key], ensure_ascii=False) + "\n"
                                                    for r in complete_rows))


if __name__ == "__main__":
    main()
