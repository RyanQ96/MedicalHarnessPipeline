"""Controlled replay of W17 early drafts on fresh, matched downstream paths."""
from copy import copy, deepcopy
from hashlib import sha256
import json
from pathlib import Path

from medharness import reconsider
from medharness.cli import load_config
from medharness.pipeline import Harness, State
from scripts.w9_run import questions
from scripts.w13_controls import arguments, batch, checked_save, preflight
from scripts.w14_run import share_checks

ARMS = ("A1", "A3", "R1", "R3")
SOURCE = Path("data/w17")


def prefix(initial, history, family, count):
    """Only the first selection and actual writing events are visible before resuming."""
    if family not in ("A", "R") or count not in (1, 3):
        raise ValueError("Invalid replay arm")
    s = State(**deepcopy(initial))
    n = len(s.events)
    events = history["events"]
    if (s.qid != history["qid"] or s.question != history["question"] or s.answer
            or [e["stage"] for e in s.events] != ["plan", "retrieve", "select"]
            or events[:n] != s.events or s.evidence != s.events[-1]["spans"]):
        raise ValueError("Mismatched pre-composition checkpoint")
    graph = ["question_links"] if family == "R" else []
    stages = graph + ["compose", "compose", "w14_step", "compose", "w14_step"]
    if [e["stage"] for e in events[n:n+len(stages)+1]] != stages + ["intervals"]:
        raise ValueError("Unexpected early stages")
    if graph and events[n]["sources"] != s.evidence:
        raise ValueError("Graph built on different evidence")
    stop = n + (len(stages) if count == 3 else len(graph) + 1)
    s.events.extend(deepcopy(events[n:stop]))
    drafts = [e for e in s.events if e["stage"] == "compose"]
    for d in drafts:
        if any(not r["spans"] or not set(r["spans"]) <= set(s.evidence) for r in d["answer"]):
            raise ValueError("Draft references an unseen span")
    s.answer = deepcopy(drafts[-1]["answer"])
    return s


def main():
    args = arguments()
    inputs = questions(args.questions)
    if args.questions.read_bytes() != (SOURCE / "locked/questions.jsonl").read_bytes():
        raise ValueError("Expected W17 question-only input")
    digests = {name: sig for sig, name in (r.split() for r in
               (SOURCE / "trace-digests.sha256").read_text().splitlines())}

    def read(path):
        key = "run/" + path
        raw = (args.out.parent / "input-source" / key).read_bytes()
        if sha256(raw).hexdigest() != digests[key]:
            raise ValueError("Invalid frozen input " + key)
        return json.loads(raw)

    cfg = load_config("configs/w15_recheck.toml")
    early = load_config("configs/w17_candidate.toml")
    early["question_graph"]["audit"] = False
    if (json.loads((SOURCE/"run/A/manifest.json").read_text())["config"] != dict(cfg, early_recompositions=2)
            or json.loads((SOURCE/"run/R/manifest.json").read_text())["config"] != early
            or cfg["policy"]["max_rounds"] != 0):
        raise ValueError("Different configuration")
    preflight(cfg)
    base = Harness(cfg)
    configs = {}
    for arm in ARMS:
        c = deepcopy(early if arm[0] == "R" else cfg)
        c.get("question_graph", c)["early_recompositions"] = int(arm[1]) - 1
        configs[arm] = c

    def one(item):
        qid, question = item
        start = read(f"input/{qid}.json")
        if (start["qid"], start["question"]) != item:
            raise ValueError("Input mismatch")
        rows = {}
        odd = int(qid[-2:]) % 2
        for family in ("AR" if odd else "RA"):
            history = read(f"{family}/traces/{qid}.json")
            for count in ((1, 3) if odd == (family == "A") else (3, 1)):
                arm = family + str(count)
                state = prefix(start, history, family, count)
                h = copy(base)
                h.cfg = configs[arm]
                h.finish_initial(*h.from_draft(state))
                reconsider.run(h, state)
                rows[arm] = checked_save(args.out / arm, state, h.cfg)
                print("Saved", qid, arm, flush=True)
        return rows

    with share_checks(include_compose=True) as counts:
        batch(args, inputs, configs, one)
    (args.out / "cache.json").write_text(json.dumps(counts))


if __name__ == "__main__":
    main()
