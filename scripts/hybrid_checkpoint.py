"""Replay two archived single-draft and no-draft panels without model calls.

The pre-review input is built exclusively from the last upstream merge, preceding
checks and their referenced records. The final answer is an audit oracle only.
Recorded model replies drive the original selection and reconsideration code.
"""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from medharness import export, question_scope, reconsider, scope_synthesis as ss
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State

CONFIG = "configs/w15_recheck.toml"


def encoded(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def digest(obj):
    return sha256(encoded(obj)).hexdigest()


def before_review(trace):
    """Stop at review. Neither a later decision nor trace.answer seeds this state."""
    prefix = []
    for event in trace["events"]:
        if event["stage"] == "scope_review":
            break
        prefix.append(event)
    else:
        raise ValueError("Missing scope review")
    prior = next((e for e in reversed(prefix) if e["stage"] in ("report_merge", "study_merge")), None)
    if prior is None:
        raise ValueError("No pre-review merge")
    s = State(trace["qid"], trace["question"], docs=trace["docs"], spans=trace["spans"],
              answer=list(prior["answer"]), events=prefix)
    bound = question_scope.years(s.question)
    nodes = {e["key"]: e for e in prefix if e["stage"] == "study_map"}
    candidates = ss.eligible_candidates(s, bound.accepts)
    metadata = {k: ss.metadata(s, k, nodes) for row in candidates.values() for k in ss.keys(s, row)}
    options = {i: dict(finding=row["text"], reports=ss.keys(s, row)) for i, row in candidates.items()}
    review = dict(question=s.question, reports=metadata, options=options)
    return s, nodes, candidates, review


def _require(expected, actual, label):
    if expected != actual:
        raise ValueError("Replay mismatch at " + label)


def _without_clock(e):
    return encoded({k: v for k, v in e.items() if k != "seconds"})


def _article_inputs(s, rows):
    spans = {i: s.spans[i] for r in rows for i in r["spans"]}
    docs = {}
    for sid, sp in spans.items():
        if sp["id"] != sid:
            raise ValueError("Unexpected span identity")
        key = sp["key"]
        doc = s.docs[key]
        if doc.get("key") != key or doc.get("pmid") not in (None, key):
            raise ValueError("Unexpected article identity")
        docs[key] = {k: doc.get(k) for k in ("key", "pmid", "pmcid", "title", "year", "authors", "journal", "doi")}
    return docs, spans


def _flagged(e):
    return {r["id"] for r in e["response"].get("violations", []) if r["reason"].strip()}


def reconstruct(trace):
    """Rebuild downstream decisions using stage-local, ordered replies only."""
    s, nodes, candidates, review = before_review(trace)
    cfg = load_config(CONFIG)
    h = SimpleNamespace(cfg=cfg, llm=object())
    cut = len(s.events)
    tail = trace["events"][cut:]
    request_digests = []

    def recorded(state, llm, stage, system, data, schema, limit):
        expected = tail[len(state.events) - cut]
        _require(expected["stage"], stage, "model call")
        request_digests.append(dict(stage=stage, sha256=digest([system, data, schema, limit])))
        state.log(stage, 0, expected["usage"], error=expected["error"], response=expected["response"])
        return {} if expected["error"] else expected["response"]

    def replay():
        raw = ss._call(s, h.llm, "scope_review", ss._SCOPE, review, ss._SCOPE_SCHEMA, 1050)
        facets = ss.clean_facets(raw, candidates)
        admitted = {cid for f in facets for cid in f["ids"]}
        pool = {k: v for k, v in candidates.items() if k in admitted}
        papers = next(e["papers"] for e in reversed(s.events) if e["stage"] == "scope_selection")
        s.log("scope_pool", 0, candidates=candidates, eligible=list(pool), facets=facets,
              years=vars(question_scope.years(s.question)), new_reports=papers)
        ss.finish(h, s, (pool, nodes, facets), cfg["scope_synthesis"]["view"])
        reconsider.run(h, s)
        return raw, pool

    with patch.object(ss, "_call", recorded), patch.object(LLM, "chat", side_effect=AssertionError("offline replay")):
        raw, pool = replay()
    rebuilt = s.events[cut:]
    _require(len(tail), len(rebuilt), "event count")
    for i, (old, new) in enumerate(zip(tail, rebuilt, strict=True), cut + 1):
        _require(_without_clock(old), _without_clock(new), f"{s.qid} #{i} {old['stage']}")
    by_stage = {e["stage"]: e for e in rebuilt}
    merge = by_stage["scope_merge"]
    earlier = [e["candidate"] for e in s.events[:cut] if e["stage"] in ("report_check", "study_check")
               and e["accepted"]]
    flagged = {stage: _flagged(by_stage[stage]) if stage in by_stage else set()
               for stage in ("scope_revision", "scope_appeal")}
    blocked = [k for k in candidates if k in flagged["scope_revision"] & flagged["scope_appeal"]]
    docs, spans = _article_inputs(s, [*candidates.values(), *s.answer])
    if export.verbatim_issues(s):
        raise ValueError("Archived answer has invalid citations")
    return dict(qid=s.qid, question=s.question, candidates=candidates, eligible=list(pool),
                checked=[k for k, row in candidates.items() if row in earlier],
                facets=raw.get("facets", []), selected=merge["selected"], answer=s.answer,
                blocked=blocked, prior_reviewed=[e["cid"] for e in rebuilt if e["stage"] == "reconsider_verdict"],
                max_sentences=cfg["focus"]["max_sentences"], docs=docs, spans=spans, metadata=review["reports"],
                cost=State(s.qid, s.question, events=trace["events"]).cost(), requests=request_digests,
                counters=dict(before=cut, replayed=len(rebuilt), final_rows=len(s.answer),
                              fallback=merge["fallback"], prior_rows=len(merge["answer"])))


def paths(root):
    """Validate the original immutable archives before decoding them."""
    for cohort, n in (("ef", 12), ("ef2", 6)):
        manifest = Path("docs/results") / cohort / "outputs.sha256"
        payload = (root / "data" / cohort / "outputs.sha256").read_bytes()
        _require(manifest.read_bytes(), payload, "trace manifest")
        files = {p: code for code, p in (line.split() for line in payload.decode().splitlines())}
        for arm in "AC":
            prefix = f"data/{cohort}/run/{arm}/traces/"
            names = sorted(p for p in files if p.startswith(prefix))
            _require(n, len(names), "trace count")
            for name in names:
                path = root / name
                raw = path.read_bytes()
                _require(files[name], sha256(raw).hexdigest(), "archive checksum")
                t = json.loads(raw)
                _require(path.stem, t["qid"], "question identity")
                row = reconstruct(t)
                _require(t["answer"], row["answer"], "final answer " + name)
                _require(t["cost"], row["cost"], "cost " + name)
                yield dict(cohort=cohort, arm=arm, **row)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True)
    p.add_argument("--out", type=Path, default=Path("data/hybrid/checkpoint"))
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    rows = list(paths(args.archive))
    data = b"".join(encoded(r) + b"\n" for r in rows)
    counts = Counter()
    for r in rows:
        counts.update(paths=1, candidates=len(r["candidates"]), checked=len(r["checked"]),
                      eligible=len(r["eligible"]), blocked=len(r["blocked"]), selected=len(r["selected"]),
                      facets=len(r["facets"]), empty_facets=sum(not f["ids"] for f in r["facets"]),
                      prior_reviewed=len(r["prior_reviewed"]), calls=len(r["requests"]), **r["counters"])
    checksum = sha256(data).hexdigest()
    summary = dict(sha256=checksum, totals=counts)
    for filename, content in (("paths.jsonl", data), ("audit.json", encoded(summary) + b"\n")):
        target = args.out / filename
        if args.check or target.exists():
            _require(content, target.read_bytes(), filename)
        else:
            args.out.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

