"""Offline readiness, guarded execution and reconstruction for one W15 baseline."""

from collections import Counter
from dataclasses import fields
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from argparse import ArgumentParser

from scripts import full_writer_inputs as cfg, full_writer_service as hosts
from scripts.p5_blind import load, require, seal, signature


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
                and expected <= 200*len(ids), "Attempt sequence drift")
        end = root/"attempts"/p.name
        if not end.is_file():
            errors["unfinished"] += 1
            continue
        final = load(end)
        require(all(final[k] == v for k,v in row.items()), "Attempt identity drift")
        require(p.name==f"{expected:05d}.json" and
                cfg.digest(root/"attempts/requests"/(p.stem+".request"))==row["request"], "POST drift")
        receipt=load(root/"attempts/receipts"/p.name)
        require(all(receipt[k]==final[k] for k in ("index","request","model","finish","prompt",
                                                   "completion","status","error")), "Receipt drift")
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
            manifest["n"] == len(rows) and signature(manifest["config"]) == load(cfg.DATA/"assets.json")["runtime"],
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
        require(not any(e["stage"].startswith("full_writer") for e in state.events), "Unexpected downstream event")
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
    require(not report["cost"]["failures"].get("unfinished"), "Unfinished attempts")
    seal(cfg.DATA/"original_summary.json",report,check)
    print("Verified original states",len(report["states"]),"errors",len(report["errors"]), "attempts",report["cost"]["attempts"])
    return report


def verify_source(code):
    lock = cfg.PAPER/"upstream.sha256"
    require(cfg.digest(lock)==code,"Unexpected controller")
    for entry in lock.read_text().splitlines():
        value,name=entry.split()
        require(cfg.digest(cfg.HERE/name)==value,"Controller drift: "+name)


def tools():
    require(Path(sys.executable) == cfg.MAIN/".venv/bin/python","Expected original .venv")
    require(all(os.environ.get(k)=="1" for k in ("HF_HUB_OFFLINE","TRANSFORMERS_OFFLINE")),"Offline required")
    result={}
    for model,port in cfg.PORTS.items():
        with tempfile.TemporaryDirectory(dir=cfg.DATA) as base:
            cmd,env = hosts.allocation(model,Path(base),"dry")
            require(cmd[0]==sys.executable and env["HF_HUB_OFFLINE"]=="1" and env["CUDA_VISIBLE_DEVICES"]=="dry"
                    and cmd[cmd.index("--port")+1]==str(port),"Unexpected launcher")
            for exe in ("ninja","nvcc","ptxas"):
                path=shutil.which(exe,path=env["PATH"])
                require(path==str(cfg.ENV/"bin"/exe),"Missing tool "+exe)
                subprocess.run([path,"--version"],env=env,check=True,capture_output=True,timeout=15)
                result[exe]=cfg.digest(Path(path))
    return result


def configure(args):
    verify_source(args.code)
    raw=args.questions.read_bytes()
    require(cfg.sha256(raw).hexdigest()==args.sha,"Question digest mismatch")
    rows=cfg.questions(raw)
    out=args.out.resolve()
    require(out.is_relative_to(cfg.HERE/"data") and out!=cfg.HERE/"data","Use a fresh data directory")
    cfg.DATA=out
    hosts.LIVE=out/"original"
    create=args.stage=="prepare"
    if create:
        out.mkdir(parents=True,exist_ok=False,mode=0o700)
    assets=cfg.prepare(raw,check=not create)
    plan=dict(code=args.code,inputs=args.sha,assets=signature(assets),tools=tools(),
              ports=cfg.PORTS,timeout=hosts.SECONDS,n=len(rows),max_attempts=200*len(rows),
              per_question=200,workers=6)
    seal(out/"plan.json",plan,not create)
    digest=cfg.digest(out/"plan.json")
    if not create:
        require(args.plan==digest,"Explicit locked plan required")
    print("Plan",digest,"count",len(rows),"asset file",cfg.digest(out/"assets.json"),flush=True)


def main():
    os.umask(0o077)
    parser=ArgumentParser()
    parser.add_argument("stage",choices=("prepare","check","dispatch","replay"))
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--questions",required=True,type=Path)
    parser.add_argument("--sha",required=True)
    parser.add_argument("--code",required=True)
    parser.add_argument("--plan")
    args=parser.parse_args()
    configure(args)
    if args.stage=="replay":
        close_batch(hosts.LIVE,True)
    else:
        require(not hosts.LIVE.exists() and not (cfg.DATA/"original.lock").exists(),"Single-use shard")
        if args.stage=="dispatch":
            try:
                hosts.dispatch()
            finally:
                if hosts.LIVE.exists():
                    close_batch(hosts.LIVE)
    if args.stage in ("dispatch","replay"):
        print("Original lock",cfg.digest(cfg.DATA/"original.lock"))


if __name__=="__main__":
    main()
