"""Replay W4 Focus checkpoints without gold, retrieval, model calls or new text."""
import argparse
import json
import os
from pathlib import Path

from medharness import evaluate, export, preserve
from medharness.cli import git_state, load_config
from medharness.pipeline import State


def replay(s, baseline, cfg):
    def checked_export():
        row = export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
        if not s.answer or export.verbatim_issues(s) or export.audit([row])["warnings"]:
            raise ValueError(f"Invalid export for {s.qid}")
        return row

    if checked_export() != baseline or s.events[-1].get("answer") != s.answer:
        raise ValueError(f"Stale answer or compose event for {s.qid}")
    routes = [i for i, e in enumerate(s.events) if e["stage"] == "route"]
    if len(routes) != 1 or "preserved" in s.events[-1]:
        raise ValueError(f"Expected one W4 route for {s.qid}")
    turn = routes[0]
    if s.events[turn]["kind"] == "focused":
        return baseline
    original = next((e["answer"] for e in reversed(s.events[:turn]) if e["stage"] == "compose"), None)
    if not original:
        raise ValueError(f"Missing draft for {s.qid}")
    preserve.restore(s, original, cfg)
    if "preserved" not in s.events[-1]:
        return baseline
    result = checked_export()
    if (result["sentences"][:-1] != baseline["sentences"]
            or result["references"][:-1] != baseline["references"]
            or len(s.answer) > cfg["focus"]["max_sentences"]):
        raise ValueError(f"Rewrite changed or budget exceeded for {s.qid}")
    return result


def run(source, out, cfg):
    manifest = json.loads((source / "manifest.json").read_text())
    if ({k: v for k, v in cfg.items() if k not in {"name", "preserve"}}
            != {k: v for k, v in manifest["config"].items() if k != "name"}):
        raise ValueError("Replay may only enable preservation")
    rows = evaluate.read_jsonl(source / "answers.jsonl")
    if not rows or len(rows) != manifest["n"] or export.audit(rows)["warnings"]:
        raise ValueError("Invalid baseline")
    out.mkdir(parents=True, exist_ok=False)
    traces = out / "traces"
    traces.mkdir()
    restored, results = {}, []
    for row in rows:
        qid = row["metadata"]["info_need_id"]
        path = source / "traces" / f"{qid}.json"
        raw = json.loads(path.read_text())
        if raw["qid"] != qid:
            raise ValueError(f"Mismatched trace for {qid}")
        s = State(**{k: raw[k] for k in State.__dataclass_fields__})
        results.append(replay(s, row, cfg))
        dest = traces / path.name
        if results[-1] == row:
            # Reuse unchanged traces in place. Keep the source run alongside the replay.
            dest.symlink_to(os.path.relpath(path, traces))
        else:
            restored[qid] = s.events[-1]["preserved"]
            raw.update(answer=s.answer, events=s.events)
            dest.write_text(json.dumps(raw, ensure_ascii=False))
    run = dict(config=cfg, source=str(source), source_answers=evaluate.digest(rows),
               n=len(results), restored=restored, git=git_state(), audit=export.audit(results)["counts"])
    (out / "manifest.json").write_text(json.dumps(run, indent=2))
    (out / "errors.jsonl").write_text("")
    (out / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results))
    return restored


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--config", default="configs/w5_preserve.toml")
    parser.add_argument("--out", type=Path, required=True, help="New directory. Unchanged traces link to the source.")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.out, load_config(args.config))))
