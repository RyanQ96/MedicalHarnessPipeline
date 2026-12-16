"""Audit scored paired runs and count paper and excerpt retention offline.

The reference PMIDs are development diagnostics only. Pass the original paired
directory as --lead-source if the expansion call was replayed from another run.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from medharness import evaluate, export
from medharness.pipeline import State


def trace(run, qid):
    return json.loads((run / "traces" / f"{qid}.json").read_text())


def cited(t):
    return {sid for sentence in t["answer"] for sid in sentence["spans"]}


def counts(t, prior, gold):
    targets = set(gold["pmids"]) - set(gold.get("out_of_corpus_pmids", []))
    shown = {t["spans"][sid]["key"] for sid in t["evidence"]}
    used = {t["spans"][sid]["key"] for sid in cited(t)}
    return Counter(targets=len(targets), retrieved=len(targets.intersection(t["docs"])),
                   selected=len(targets & shown), cited=len(targets & used),
                   prior_spans=len(prior), visible=len(prior.intersection(t["evidence"])),
                   retained=len(prior & cited(t)))


def expansion(t):
    return next(e for e in t["events"] if e["stage"] == "expand")


def extra_tokens(t, draft, source):
    events = t["events"][len(draft["events"]):]
    usages = [e["usage"] for e in events if e.get("usage")]
    if not expansion(t)["usage"]:
        if source is None:
            return None
        original = expansion(trace(source / "incremental", t["qid"]))
        if original["leads"] != expansion(t)["leads"] or not original["usage"]:
            raise ValueError(f"Invalid lead source for {t['qid']}")
        usages.append(original["usage"])
    return sum(u["prompt"] + u["completion"] for u in usages)


def summarize(root, gold, source=None):
    refs = {g["qid"]: g for g in evaluate.read_jsonl(gold)}
    paths = [root / name for name in ("rewrite", "incremental", "checked")]
    if not paths[-1].exists():
        paths.pop()
    manifest = json.loads((root / "incremental" / "manifest.json").read_text())
    drafts = [Path(p) for p in manifest["drafts"]]
    answers = {}
    for run in paths:
        rows = evaluate.read_jsonl(run / "answers.jsonl")
        answers[run] = {r["metadata"]["info_need_id"]: r for r in rows}
        if len(answers[run]) != len(rows) or set(answers[run]) != refs.keys() or export.audit(rows)["warnings"]:
            raise ValueError(f"Invalid or mismatched output set in {run}")
    stats = {name: Counter() for name in ["draft", *(p.name for p in paths)]}
    tokens = {p.name: [] for p in paths}
    decisions = Counter()
    seen, protocols = {}, set()
    for qid, ref in refs.items():
        draft, = (trace(p, qid) for p in drafts if (p / "traces" / f"{qid}.json").exists())
        prior = cited(draft)
        stats["draft"].update(counts(draft, prior, ref))
        window = None
        for run in paths:
            t = trace(run, qid)
            row = answers[run][qid]
            j = json.loads((run / "judge_v2" / f"{qid}.json").read_text())
            protocols.add((j["judge"], j["protocol"]))
            if (j["answer_hash"] != evaluate.digest(row) or j["gold_hash"] != evaluate.digest(ref)
                    or j != seen.setdefault(j["key"], j)):
                raise ValueError(f"Stale or conflicting judgment in {run} for {qid}")
            state = State(**{k: t[k] for k in State.__dataclass_fields__})
            cfg = manifest["config"]
            if (t["question"] != ref["question"] or t["events"][:len(draft["events"])] != draft["events"]
                    or export.verbatim_issues(state) or not state.answer
                    or export.render(state, cfg["team_id"], cfg["submission_id"],
                                     cfg["export"]["citation_field"]) != row):
                raise ValueError(f"Stale trace or draft in {run} for {qid}")
            current = [t["spans"][sid] for sid in t["evidence"]]
            if (window is not None and window != current) or not prior.issubset(t["evidence"]):
                raise ValueError(f"Changed inputs or missing prior citations for {qid}")
            window = current
            stats[run.name].update(counts(t, prior, ref))
            stats[run.name]["covered"] += j["counts"]["covered"]
            tokens[run.name].append(extra_tokens(t, draft, source))
            for e in t["events"][len(draft["events"]):]:
                for d in e.get("decisions", []):
                    decisions[("accepted_" if d["accepted"] else "rejected_") + d["op"]] += 1
    if len(protocols) != 1:
        raise ValueError("Expected a single judge protocol")
    for name, values in tokens.items():
        if None not in values:
            stats[name]["mean_extra_tokens"] = round(sum(values) / len(values), 1)
    return dict(questions=len(refs), arms=stats, decisions=decisions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paired", type=Path)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--lead-source", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.paired, args.gold, args.lead_source), indent=2))
