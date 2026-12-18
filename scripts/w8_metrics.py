"""Reference-free sentence audit then citation-screened semantic coverage for a frozen run.

The semantic matcher also writes the answers. This is an offline diagnostic only.
No v2 scores or fixed Demo target partition are needed. Counts are micro totals.
"""
import argparse
import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from medharness import export
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from medharness.llm import LLM
from scripts import w7_eval as w7, w7_semantic as semantic
from scripts.grounded_rank import CachedJudge


def fact_id(qid, nugget):
    prefix = re.fullmatch(r"[A-Za-z0-9_]+_(\d+)", qid)
    suffix = re.fullmatch(r"n(\d+)", nugget)
    if not prefix or not suffix or not int(prefix[1]) or not int(suffix[1]):
        raise ValueError(f"Invalid target identifier {qid}/{nugget}")
    return f"{int(prefix[1])}.{int(suffix[1])}"


def check_run(run, gold, rows, manifest, *, allow_empty=False):
    answers = {r["metadata"]["info_need_id"]: r for r in rows}
    if (not gold or manifest["errors"] or manifest["n"] != len(gold) or len(gold) != len(rows)
            or set(answers) != {g["qid"] for g in gold} or export.audit(rows)["warnings"]):
        raise ValueError("Expected one valid answer per question and a complete run")
    seen = set()
    questions = []
    for g in gold:
        qid = g["qid"]
        if not g["nuggets"]:
            raise ValueError(f"Missing targets for {qid}")
        for n in g["nuggets"]:
            ident = fact_id(qid, n["id"])
            if ident in seen or not n["text"].strip():
                raise ValueError(f"Invalid or duplicate target {ident}")
            seen.add(ident)
        row = answers[qid]
        meta = row["metadata"]
        obj = json.loads((run / "traces" / f"{qid}.json").read_text())
        trace = SimpleNamespace(**obj)
        field = "record_id" if row["references"] and "record_id" in row["references"][0] else "citation"
        if (trace.qid != qid or trace.question != g["question"] or (not allow_empty and not trace.answer)
                or any(not a["text"].strip() for a in trace.answer) or export.verbatim_issues(trace)
                or row != export.render(trace, meta["team_id"], meta["submission_id"], field)):
            raise ValueError(f"Invalid answer, trace or citation for {qid}")
        usage = [e["usage"] for e in trace.events if e.get("usage")]
        if any(sum(u[k] for u in usage) != trace.cost[k + "_tokens"] for k in ("prompt", "completion")):
            raise ValueError(f"Inconsistent generation token counts for {qid}")
        gen = trace.cost["prompt_tokens"] + trace.cost["completion_tokens"]
        prompt = sum(e["usage"]["prompt"] for e in trace.events if e["stage"] == "focus_write" and e.get("usage"))
        q = dict(qid=qid, gen_tokens=gen, focus_prompt_tokens=prompt,
                 hashes=dict(trace=digest(obj), answer=digest(row), gold=digest(g)))
        questions.append((q, trace, row))
    return questions


def restore_quality(path, fingerprint, questions):
    source = json.loads(path.read_text())
    saved = {q["qid"]: q for q in source["questions"]}
    if (source["protocol"]["quality"] != fingerprint or len(saved) != len(source["questions"])
            or set(saved) != {q["qid"] for q, _, _ in questions}):
        raise ValueError("Quality protocol or question set changed")
    for q, _, _ in questions:
        prior = saved[q["qid"]]
        if any(prior["hashes"][k] != q["hashes"][k] for k in ("trace", "answer")):
            raise ValueError(f"Stale quality report for {q['qid']}")
        q["quality"] = prior["quality"]
    return digest(source)


def score(run, gold_path, cache, workers=6, quality_from=None):
    gold = read_jsonl(gold_path)
    manifest = json.loads((run / "manifest.json").read_text())
    checked = check_run(run, gold, read_jsonl(run / "answers.jsonl"), manifest)
    support = load_config(w7.ROOT / "configs/judge_v2.toml")["llm"]
    matcher = load_config(w7.ROOT / "configs/w6_claims.toml")["llm"]
    fingerprint = digest([Path(w7.__file__).read_text(), support])
    if fingerprint != semantic.QUALITY or matcher["model"] != "Qwen/Qwen3.5-35B-A3B":
        raise ValueError("Expected W7 citation screen and frozen Writer matcher")
    protocol = dict(quality=fingerprint, support_model=support["model"], matcher=semantic.rank.PROTOCOL,
                    retry=semantic.rank.RETRY_PROTOCOL, matcher_config=digest(matcher), model=matcher["model"],
                    gold_sha256=hashlib.sha256(gold_path.read_bytes()).hexdigest(), manifest=digest(manifest),
                    script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), calibrated=False)
    with ThreadPoolExecutor(workers) as pool:
        if quality_from:
            protocol["quality_from"] = restore_quality(quality_from, fingerprint, checked)
        else:
            llm = LLM(**support)
            reviews = pool.map(lambda item: w7.review(llm, item[1]), checked)
            for (q, _, _), review in zip(checked, reviews, strict=True):
                q["quality"] = review

        requests = []
        for (q, _, row), g in zip(checked, gold, strict=True):
            review = q["quality"]
            selected = semantic.eligible(row["sentences"], review)
            counts = review["counts"]
            if (any(type(s[k]) is not bool for s in review["sentences"] for k in ("on_target", "adds_information"))
                    or counts["on_target"] != sum(s["on_target"] for s in review["sentences"])
                    or counts["no_new_content"] != sum(not s["adds_information"] for s in review["sentences"])):
                raise ValueError("Invalid relevance or redundancy counts")
            q.update(eligible=[s["sentence"] for s in selected], targets=[], supported=counts["full"],
                     sentences=counts["sentences"], relevant=counts["on_target"], overreach=counts["overreach"],
                     repeats=counts["no_new_content"])
            requests.extend((q, fact_id(q["qid"], n["id"]), selected, n["text"]) for n in g["nuggets"])

        ask = CachedJudge(matcher, cache)
        results = pool.map(lambda request: semantic.match(ask, *request[1:]), requests)
        for (q, _, _, _), result in zip(requests, results, strict=True):
            q["targets"].append(result)
    questions = [q for q, _, _ in checked]
    for q in questions:
        q["hits"] = [t["id"] for t in q["targets"] if t["hit"]]
    fields = ("supported", "sentences", "relevant", "overreach", "repeats", "gen_tokens", "focus_prompt_tokens")
    totals = {k: sum(q[k] for q in questions) for k in fields}
    hits = [h for q in questions for h in q["hits"]]
    totals.update(hits=hits, covered=len(hits), reference=len(requests), eligible=sum(len(q["eligible"]) for q in questions))
    return dict(protocol=protocol, totals=totals, questions=questions)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("run", type=Path)
    p.add_argument("--gold", type=Path, required=True)
    p.add_argument("--cache", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--quality-from", type=Path, help="Reuse W7/W8 reviews only for identical answer and trace hashes")
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    if args.out.resolve() in {x.resolve() for x in (args.gold, args.quality_from, args.run / "manifest.json",
                                                    args.run / "answers.jsonl") if x}:
        p.error("Use a separate report path")
    report = score(args.run, args.gold, args.cache, args.workers, args.quality_from)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report["totals"]))


if __name__ == "__main__":
    main()
