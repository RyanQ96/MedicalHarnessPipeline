"""Audit exact W2 edit proposals without resampling draft, search, selection or edits."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import evaluate, export
from medharness.cli import git_state
from medharness.llm import LLM
from medharness.pipeline import Harness, State


def replay(h, t, draft):
    """Rewind only the last revision and its postprocessing before applying the edit check."""
    state = State(**{key: t[key] for key in State.__dataclass_fields__})
    idx = next(i for i in reversed(range(len(state.events))) if state.events[i]["stage"] == "compose")
    event = state.events[idx]
    if "changes" not in event:
        if state.answer != draft["answer"]:
            raise ValueError("Cannot audit a non-incremental answer")
        return state
    if any(e["stage"] != "intervals" for e in state.events[idx + 1:]):
        raise ValueError("Unexpected operations following revision")
    if draft["events"] != state.events[:len(draft["events"])] or draft["question"] != state.question:
        raise ValueError("Draft differs from the original checkpoint")
    state.events = state.events[:idx]
    state.answer = draft["answer"]
    state.events.append(dict(stage="propose_edits", proposals=event["changes"], seconds=event["seconds"],
                             usage=event["usage"], replay=True))
    h.check_edits(state, event["changes"])
    h.verify(state)
    return state


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    manifest = json.loads((args.source / "manifest.json").read_text())
    if manifest["arm"] != "incremental":
        raise ValueError("Use an incremental run")
    cfg = manifest["config"]
    cfg["revision"]["audit"] = True
    cfg["revision"].setdefault("audit_max_tokens", 1400)
    # This replay uses only the writer and the immutable source trace.
    h = Harness.__new__(Harness)
    h.llm, h.cfg = LLM(**cfg["llm"]), cfg
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "traces").mkdir()
    def one(row):
        qid = row["metadata"]["info_need_id"]
        name = f"{qid}.json"
        t = json.loads((args.source / "traces" / name).read_text())
        draft, = [d for d in (Path(root) / "traces" / name for root in manifest["drafts"]) if d.exists()]
        state = replay(h, t, json.loads(draft.read_text()))
        row = export.render(state, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
        if not state.answer or export.verbatim_issues(state) or export.audit([row])["warnings"]:
            raise ValueError(f"Invalid answer {qid}")
        trace = dict(vars(state), cost=state.cost(), verbatim_issues=[])
        (args.out / "traces" / name).write_text(json.dumps(trace, ensure_ascii=False))
        return row
    with ThreadPoolExecutor(cfg["run"]["workers"]) as pool:
        rows = list(pool.map(one, evaluate.read_jsonl(args.source / "answers.jsonl")))
    (args.out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    (args.out / "errors.jsonl").write_text("")
    info = dict(config=cfg, arm="checked", source=str(args.source), n=len(rows), git=git_state(), errors=0,
                audit=export.audit(rows)["counts"])
    (args.out / "manifest.json").write_text(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
