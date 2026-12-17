"""Replay the W7 Graph Writer checkpoint in a study-view x extractive-compression experiment."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time

from medharness import adaptive, export, focus
from medharness.cli import git_state, load_config
from medharness.pipeline import Harness, State
from scripts.w7_replay import extraction, window_id, write_row


ARMS = {f"{key}{n}": dict(study=key == "S", fraction=n/100) for key in "GS" for n in (100, 55)}


def restore(trace):
    """Read only original source cache, initial answers and events before the final Writer."""
    events = trace["events"]
    end, = [i for i, v in enumerate(events) if v["stage"] == "focus_write"]
    start = max(i for i, v in enumerate(events[:end]) if v["stage"] == "select")
    prefix = events[:start+1]
    draft, = [v for v in prefix if v["stage"] == "compose"]
    short, = [v for v in prefix if v["stage"] == "focus_papers"]
    ids = prefix[-1]["spans"]
    allowed = {i for v in prefix if v["stage"] == "select" for i in v["spans"]}
    allowed.update(i for a in draft["answer"] for i in a["spans"])
    if not ids or len(set(ids)) != len(ids) or not draft["answer"]:
        raise ValueError("Missing input or duplicate source lines")
    s = State(trace["qid"], trace["question"], plan=deepcopy(trace["plan"]), docs=deepcopy(trace["docs"]),
              rounds=deepcopy(trace["rounds"]), spans={i: trace["spans"][i].copy() for i in sorted(allowed)},
              evidence=list(ids), answer=deepcopy(draft["answer"]), events=deepcopy(prefix))
    s.events.extend(extraction(trace, s, ids))
    return s, short["kind"], prefix[-1]["retained_for_verification"]


def replay(h, trace):
    s, kind, retained = restore(trace)
    original = s.answer
    window = window_id(s, s.evidence)
    proposal = focus.compose(h, s, kind, h.cfg["focus"])
    if not proposal:
        raise ValueError(f"Empty or invalid focus proposal for {s.qid}")
    view = s.events[-2]
    if view["stage"] != "writer_input" or not all(set(x["spans"]) <= set(view["spans"]) for x in proposal):
        raise ValueError("Unexpected Writer inputs")
    s.evidence = list(dict.fromkeys(s.evidence + retained))
    s.answer = proposal
    h.verify(s)
    adaptive.reconcile(h, s, original, preserve_order=True, limit=h.cfg["focus"]["max_sentences"])
    return s, dict(window=window, visible=window_id(s, view["spans"]), chars=view["chars"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--arm", required=True, choices=ARMS)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    base = json.loads((a.base / "manifest.json").read_text())
    paths = sorted((a.base / "traces").glob("*.json"))
    cfg = base["config"]
    if (len(paths) != base["n"] or base["errors"] or cfg.get("result_view", {}).get("mode") != "graph"
            or cfg.get("coverage_revision") or cfg.get("writer_input") or cfg.get("clinical_review")
            or any(cfg.get(k) != v for k, v in load_config("configs/w6_claims.toml").items() if k != "name")):
        raise ValueError("Need an unmodified W7 graph or W8 control run")
    cfg["writer_input"] = ARMS[a.arm]
    (a.out / "traces").mkdir(parents=True, exist_ok=False)
    engine = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    begin = time.monotonic()

    def one(path):
        raw = path.read_bytes()
        t = json.loads(raw)
        if t["qid"] != path.stem:
            raise ValueError("Incorrect trace filename")
        s, info = replay(engine, t)
        info["source_sha256"] = hashlib.sha256(raw).hexdigest()
        return write_row(s, cfg, a.out), dict(qid=s.qid, question=s.question, plan=s.plan), info

    with ThreadPoolExecutor(a.workers) as pool:
        results = list(pool.map(one, paths))
    rows, plans, details = zip(*results)
    manifest = dict(config=cfg, git=git_state(), n=len(rows), errors=0, arm=a.arm,
                    indexes=base["indexes"], base=str(a.base), seconds=round(time.monotonic()-begin, 2),
                    questions={v["qid"]: m for v, m in zip(plans, details)}, audit=export.audit(rows)["counts"])
    for name, items in (("answers", rows), ("plans", plans), ("errors", [])):
        (a.out / (name + ".jsonl")).write_text("".join(json.dumps(v, ensure_ascii=False) + "\n" for v in items))
    (a.out / "manifest.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
