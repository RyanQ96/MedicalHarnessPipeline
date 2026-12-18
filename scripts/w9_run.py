"""Five paired arms sharing all upstream decisions. Accept question-only JSONL."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
import hashlib
import json
from pathlib import Path
import re

from medharness import adaptive, export, focus, result_memory, study_context
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness


ARMS = "ABRCD"


def questions(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if not rows or any(set(r) != {"info_need_id", "info_need"} or not r["info_need"].strip()
                       or not re.fullmatch(r"[A-Za-z0-9_-]+", r["info_need_id"]) for r in rows):
        raise ValueError("Expected question-only rows")
    result = [(r["info_need_id"], r["info_need"]) for r in rows]
    if len(dict(result)) != len(rows):
        raise ValueError("Duplicate question id")
    return result


def arms():
    a = load_config("configs/w8_study.toml")
    d = load_config("configs/w9_candidate.toml")
    b = dict(a, study_context=d["study_context"])
    r = dict(a, primary=d["primary"])
    c = dict(r, writer_input=d["writer_input"])
    if d != dict(c, name=d["name"], study_context=b["study_context"]):
        raise ValueError("Unexpected changes between arms")
    return {name: dict(cfg, name="w9-" + name) for name, cfg in zip(ARMS, [a, b, r, c, d], strict=True)}


def branch(h, s, window):
    retained = focus.open_window(h, s, window)
    return s, retained


def paired(models, qid, question):
    a = models["A"]
    s, acquired = a.initial(qid, question)
    window = focus.prepare_window(a, s) if acquired else None
    if window is None:
        if acquired:
            adaptive.update(a, s)
        baseline = a.finalize(s)
        return dict.fromkeys(ARMS, baseline)
    # Deep copies precede all generation, even for the study-context control.
    x, old = branch(a, deepcopy(s), window)
    y, new = branch(models["R"], s, window)
    result_memory.prepare(a, x, x.evidence)
    if x.evidence == y.evidence and all(x.spans[i] == y.spans[i] for i in x.evidence) and old == new:
        # Same visible evidence and anchors. Reuse one synthesis for identical interventions.
        event = next(e for e in y.events if e["stage"] == "primary_selection")
        y = None
        z, new = deepcopy(x), old
        z.events.insert(next(i for i in range(len(z.events)-1, -1, -1)
                             if z.events[i]["stage"] == "select"), event)
    else:
        result_memory.prepare(models["R"], y, y.evidence)
        z = deepcopy(y)

    def write(k, state, retained):
        h = models[k]
        return h.finalize(focus.synthesize(h, state, window, retained))

    original = write("A", x, old)
    checked = study_context.audit_focus(models["B"], deepcopy(original))
    if y is not None:
        rescued = write("R", y, new)
    else:
        rescued = deepcopy(original)
        rescued.events.insert(next(i for i in range(len(rescued.events)-1, -1, -1)
                                   if rescued.events[i]["stage"] == "select"), event)
    balanced = write("C", z, new)
    full = study_context.audit_focus(models["D"], deepcopy(balanced))
    return dict(A=original, B=checked, R=rescued, C=balanced, D=full)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=5)
    args = p.parse_args()
    inputs = questions(args.questions)
    cfg = arms()
    model = Harness(cfg["A"])
    models = {}
    for key, config in cfg.items():
        models[key] = copy(model)
        models[key].cfg = config
    args.out.mkdir(parents=True, exist_ok=False)
    for key in ARMS:
        (args.out / key / "traces").mkdir(parents=True)

    def one(item):
        qid, query = item
        states = paired(models, qid, query)
        rows = {}
        for key, state in states.items():
            config = cfg[key]
            issues = export.verbatim_issues(state)
            if issues:
                raise ValueError(f"Non-verbatim citations for {qid}/{key}")
            trace = dict(state.to_json(), cost=state.cost(), verbatim_issues=issues)
            (args.out / key / "traces" / f"{qid}.json").write_text(json.dumps(trace, ensure_ascii=False))
            rows[key] = export.render(state, config["team_id"], config["submission_id"],
                                      config["export"]["citation_field"])
        print("saved", qid, flush=True)
        return rows

    with ThreadPoolExecutor(args.workers) as executor:
        complete = list(executor.map(one, inputs))
    revision = git_state()
    for key, config in cfg.items():
        path = args.out / key
        manifest = dict(config=config, n=len(inputs), errors=[], git=revision,
                        inputs=hashlib.sha256(args.questions.read_bytes()).hexdigest())
        (path / "manifest.json").write_text(json.dumps(manifest, indent=2))
        (path / "answers.jsonl").write_text("".join(json.dumps(r[key], ensure_ascii=False) + "\n" for r in complete))


if __name__ == "__main__":
    main()
