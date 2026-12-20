"""Offline readiness, guarded execution and reconstruction for one W15 baseline."""
from argparse import ArgumentParser
from collections import Counter
from dataclasses import fields
import json
import os
from pathlib import Path
import tempfile

from scripts import full_writer_inputs as cfg, full_writer_service as hosts
from scripts.p5_blind import load, require, seal, signature


def preflight():
    for row in (cfg.PAPER/"freeze.sha256").read_text().splitlines():
        expected, name = row.split()
        require(cfg.digest(cfg.HERE/name) == expected, "Frozen code changed: "+name)
    cfg.prepare(check=True)
    for key in cfg.PORTS:
        with tempfile.TemporaryDirectory(dir=cfg.DATA) as base:
            args, env = hosts.allocation(key,Path(base),"dry")
            require(env["HF_HUB_OFFLINE"] == "1" and env["CUDA_VISIBLE_DEVICES"] == "dry" and
                    args[args.index("--port")+1] == str(cfg.PORTS[key]), "Invalid launch specification")


def read_rows(path):
    return [json.loads(x) for x in path.read_bytes().splitlines()]


def usage(root, ids):
    starts = sorted((root/"attempts/starts").glob("*.json"))
    counts = Counter()
    totals = Counter()
    errors = Counter()
    for expected,p in enumerate(starts,1):
        row = load(p)
        q = row["qid"]
        counts[q] += 1
        require(row["index"] == expected and q in ids and counts[q] == row["ordinal"] <= 200
                and expected <= 1200, "Attempt sequence drift")
        end = root/"attempts"/p.name
        if not end.is_file():
            errors["unfinished"] += 1
            continue
        final = load(end)
        require(all(final[k] == v for k,v in row.items()), "Attempt identity drift")
        if final["error"]:
            errors[final["error"]] += 1
        for k in ("prompt","completion"):
            if final[k] is None:
                totals[k+"_unknown"] += 1
            else:
                totals[k] += final[k]
        totals["finish_"+str(final["finish"])] += 1
    return dict(attempts=len(starts), by_id=counts, metered=totals, failures=errors)


def inspect(root):
    from medharness import export
    from medharness.pipeline import State

    rows = cfg.questions()
    ids = [q["info_need_id"] for q in rows]
    cost = usage(root,ids)
    run = root/"run"
    manifest = load(run/"manifest.json")
    require(manifest["git"]["commit"] == cfg.BASELINE and manifest["plans_from"] is None and
            manifest["n"] == 6 and signature(manifest["config"]) == load(cfg.PAPER/"assets.json")["runtime"],
            "Wrong CLI run")
    answers = read_rows(run/"answers.jsonl")
    failed = [r["qid"] for r in read_rows(run/"errors.jsonl")]
    require(len(failed)==len(set(failed))==manifest["errors"] and set(failed)<=set(ids), "Error rows")
    config = manifest["config"]
    states = {}
    for q,a in zip(rows, answers, strict=True):
        qid, question = q["info_need_id"], q["info_need"]
        if qid in failed:
            require(a==export.empty_row(qid,question,config["team_id"],config["submission_id"]),
                    "Wrong error row")
            continue
        path = run/"traces"/(qid+".json")
        trace = load(path)
        state = State(**{f.name:trace[f.name] for f in fields(State)})
        require(state.qid==qid and state.question==question and state.events and
                state.events[0]["stage"]=="plan" and not state.events[0].get("replay"), "Plan replay")
        require(export.render(state,config["team_id"],config["submission_id"],
                              config["export"]["citation_field"])==a, "Export mismatch")
        require(export.verbatim_issues(state)==trace["verbatim_issues"], "Verbatim replay mismatch")
        states[qid] = dict(trace=cfg.digest(path), export=signature(a),
                           stages=[e["stage"] for e in state.events[-5:]],
                           docs=len(state.docs), spans=len(state.spans), evidence=len(state.evidence),
                           sentences=len(state.answer), events=len(state.events),
                           verbatim_issues=len(trace["verbatim_issues"]))
    return dict(cost=cost, errors=failed, states=states,
                elapsed=load(root/"closed.json")["elapsed"])


def close_batch(root, check=False):
    # Lock raw CLI files and physical records even if interruption prevented an answer.
    files = sorted(k for k in root.rglob("*") if k.is_file() and
                   (k.relative_to(root).parts[0] in ("run","attempts") or
                    (k.suffix in (".json",".jsonl",".lock") and len(k.relative_to(root).parts)<3)))
    seal(cfg.DATA/"original.lock",{str(k.relative_to(root)):cfg.digest(k) for k in files},check)
    if not (root/"cli_done.json").exists() or (root/"failure.json").exists():
        raise RuntimeError("Incomplete batch retained")
    report = inspect(root)
    seal(cfg.DATA/"original_summary.json",report,check)
    print("CLI complete",len(report["states"]),"of 6,",report["cost"]["attempts"],"attempts")


if __name__ == "__main__":
    os.umask(0o077)
    args = ArgumentParser(description=__doc__)
    args.add_argument("stage",choices=("preflight","dispatch","replay"),default="preflight",nargs="?")
    stage = args.parse_args().stage
    preflight()
    if stage=="dispatch":
        require(not hosts.LIVE.exists() and not (cfg.DATA/"original.lock").exists(),"A single run only")
        try:
            hosts.dispatch()
        finally:
            if hosts.LIVE.exists():
                close_batch(hosts.LIVE)
    elif stage=="replay":
        close_batch(hosts.LIVE, True)
    else:
        print("Source, six-question panel, CPU inputs and both service specifications verified")
