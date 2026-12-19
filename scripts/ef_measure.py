"""Offline evidence-first ablation. Requires fresh masked reads of the current outputs.

Grounded credit requires a complete, fully supported group for each reader. Groups
in the notebook use one-based sentence positions. The raw vote file keeps the
masked IDs. Span presence and exact draft matches are diagnostics only.
"""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import export
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from scripts.trace_windows import expansion_spans
from scripts.w7_eval import LABELS
from scripts.w8_blind import build, score
from scripts.w8_metrics import fact_id
from scripts.w12_report import load, summarize
from scripts.w16_measure import compare, paired
from scripts.w17_measure import stats_for

GOLD = Path("/home/qiurui96/MedicalHarness/data/w17/locked/gold.jsonl")


def tokens(events):
    return sum(e["usage"]["prompt"] + e["usage"]["completion"] for e in events if e.get("usage"))


def spans(rows):
    return list(dict.fromkeys(sid for row in rows for sid in row["spans"]))


def trace_path(trace, arm, lineage=None):
    """Separate an initial draft from all later writers and final selection events."""
    events, answer = trace["events"], trace["answer"]
    if [e["stage"] for e in events[:3]] != ["plan", "retrieve", "select"]:
        raise ValueError("Missing initial evidence checkpoint")
    start, = [i for i, e in enumerate(events) if e["stage"] == "expand"]
    drafts = [e for e in events[:start] if e["stage"] == "compose"]
    draft = drafts[-1]["answer"] if drafts else []
    initial = events[2]["spans"]
    if not set(spans(draft)) <= set(initial):
        raise ValueError("Early draft cites unseen evidence")
    if arm in ("A", "B", "C") and len(drafts) != int(arm != "C"):
        raise ValueError(f"Unexpected initial compose count for {arm}")

    def first(stage):
        return next((e for e in events if e["stage"] == stage), {})

    selection = next((e for e in events if e["stage"] == "select" and "retained" in e), None)
    window = expansion_spans(events) if selection else []
    retained = selection["retained"] if selection else []
    if selection and arm in ("A", "B", "C") and retained != spans(draft):
        raise ValueError("Expansion did not preserve the draft citations")
    checks = [e for e in events if e.get("sentence_id", "").startswith("D")]
    reconcile = next((e for e in events if e["stage"] == "compose" and "decisions" in e), {})
    if arm in ("B", "C"):
        marker = first("draft_ablation")
        if (marker.get("arm") != arm or marker.get("draft_sentences") != len(draft)
                or marker.get("retained") != spans(draft) or checks
                or any(k.startswith("D") for k in reconcile.get("selected", []))):
            raise ValueError("Wrong intervention or draft leaked into verification")

    kind = first("route").get("kind")
    route = "narrow" if kind == "focused" else ("deep" if kind else "no_route")
    writer = window if route == "narrow" else first("writer_input").get("spans", [])
    fallback = first("draft_fallback")
    if fallback:
        writer = fallback["spans"]
    proposal = next((e["answer"] for e in events[start:] if e["stage"] in ("compose", "focus_write") and e["answer"]
                     and "decisions" not in e and not e.get("kept_previous")), [])
    checked = [e for e in events if e["stage"] == "claim_decision"]
    decisions = {e["sentence_id"]: e["result"] for e in checked if e["result"]}
    aliases = []
    other = [r for k, r in decisions.items() if not k.startswith("D")]
    later = other
    if lineage is not None:
        groups = [g for batch in lineage for g in batch]
        if [g["checked"] for g in groups] != [e["sentence_id"] for e in checked]:
            raise ValueError("Lineage disagrees with the actual verification calls")
        for group in groups:
            labels = group["origins"]
            if (not labels or labels[0] != group["checked"] or not group["spans"]
                    or any(i not in trace["spans"] for i in group["spans"])
                    or (arm in ("B", "C") and any(k.startswith("D") for k in labels))):
                raise ValueError("Invalid claim origins or citations")
            if {k[0] for k in labels} >= {"A", "D"}:
                aliases.append(group["checked"])
        # Compare successful late claims in their original order, including a
        # late claim checked once under the early key after deduplication.
        origin_rows = [(int(k[1:]), decisions[g["checked"]]) for g in groups if g["checked"] in decisions
                       for k in g["origins"] if k.startswith("A")]
        later = [r for _, r in sorted(origin_rows, key=lambda x: x[0])]
    verified = [r for k, r in decisions.items() if k.startswith("D")]
    readers = [e["candidate"] for e in events
               if e["stage"] in ("report_check", "study_check") and e.get("accepted")]
    # A duplicate can be checked under D alone after candidate deduplication.
    matched = [i for i, r in enumerate(answer, 1) if r in verified]
    duplicates = [decisions[k] for k in aliases if k in decisions]
    unique = [i for i in matched if answer[i - 1] not in other + readers + proposal + duplicates]
    report, pool = first("report_merge"), first("scope_pool")
    path = dict(route=route, kind=kind, initial=initial, draft=draft, retained=retained,
                leads=events[start]["leads"], window=window, writer_spans=writer, proposal=proposal,
                draft_verified=verified, proposal_verified=later, reader_accepted=readers,
                report_sources=[(e["key"], e["sources"]) for e in events if e["stage"] == "report_read"],
                papers=report.get("papers", []), merged=report.get("answer", []),
                candidates=pool.get("candidates", {}), eligible=pool.get("eligible", []),
                final=answer, fallback=first("draft_fallback").get("reason"))
    usage = [e["usage"] for e in events[start:] if e.get("usage")]
    stats = dict(route=route, drafts=len(drafts), draft_tokens=tokens(drafts),
                 draft_check_tokens=tokens(checks), draft_verified=len(verified), shared_origins=len(aliases),
                 draft_final=len(matched), draft_only_final=len(unique), draft_only_positions=unique,
                 readbacks=sum(e["stage"] == "readback" for e in events),
                 fallback=int(bool(fallback)), prefix_tokens=tokens(events[:start]),
                 downstream_tokens=tokens(events[start:]), replayed_calls=sum(bool(u.get("replayed")) for u in usage),
                 downstream_request_seconds=round(sum(u["seconds"] for u in usage if not u.get("replayed")), 3))
    return path, stats


def target_map(g, votes, ids, entry, path, stats):
    full = {i for i, row in enumerate(entry["answer"], 1) if row["support"] == "full"}
    stages = dict(initial=path["initial"], draft=spans(path["draft"]), window=path["window"],
                  writer=path["writer_spans"], proposal=spans(path["proposal"]),
                  reader=[sid for _, lines in path["report_sources"] for sid in lines],
                  candidates=spans(path["candidates"].values()), final=spans(path["final"]))
    result = {}
    for n in g["nuggets"]:
        tid = fact_id(g["qid"], n["id"])
        v = votes[tid]
        groups = [[[ids.index(i) + 1 for i in bundle] for bundle in choices] for choices in v["groups"]]
        grounded = all(any(set(bundle) <= full for bundle in choices) for choices in groups)
        needed = set(n["source_span_ids"])
        result[tid] = dict(groups=groups, credited=v["both"], grounded=grounded,
                           cited_at=[k for k, lines in stages.items() if needed and needed.issubset(lines)])
    stats["grounded_ids"] = [k for k, v in result.items() if v["grounded"]]
    if len(stats["grounded_ids"]) != stats["grounded"]:
        raise ValueError("Grounded target groups disagree with the scorer")
    return result


def changes(row, paths, pair):
    candidate, base = pair.split("-")
    a, b = paths[candidate], paths[base]
    if a["initial"] != b["initial"]:
        raise ValueError("Initial evidence differs between arms")
    if {candidate, base} == {"A", "B"} and any(a[k] != b[k] for k in ("draft", "retained")):
        raise ValueError("Draft or retained citations differ before D verification")
    new, old = (set(row[k]["grounded_ids"]) for k in (candidate, base))
    return dict(**paired(row, pair), route=b["route"], grounded_gained=sorted(new - old),
                grounded_lost=sorted(old - new), grounded_delta=len(new) - len(old),
                **{k + "_changed": int(v != b[k]) for k, v in a.items() if k != "initial"})


def compare_paths(rows, arms, totals, records):
    result = {}
    grounded = [{k: dict(r[k], credited=r[k]["grounded_ids"]) for k in arms} | {"qid": r["qid"]}
                for r in rows]
    for base, candidate in combinations(arms, 2):
        pair = f"{candidate}-{base}"
        matched = [r for r in records if r["pair"] == pair]
        metrics = compare(rows, pair, totals)
        metrics["grounded"] = compare(grounded, pair, totals)
        for route in ("narrow", "deep", "no_route"):
            subset = [r for r in matched if r["route"] == route]
            if subset:
                metrics[route] = dict(n=len(subset), **{
                    k: sum(r[k] for r in subset) for k, v in subset[0].items() if type(v) is int})
        result[pair] = metrics
    return result


def audit_inputs(root, runs, gold, cfg):
    qids = {g["qid"] for g in gold}
    if not gold or len(qids) != len(gold) or any(not g["nuggets"] for g in gold):
        raise ValueError("Empty or duplicate question set")
    hashes = root / "outputs.sha256"
    if hashes.exists():
        expected = {}
        for line in hashes.read_text().splitlines():
            code, name = line.split(maxsplit=1)
            path = Path(name)
            local = Path(*path.parts[-3 if name.endswith(".audit.json") else -4:])
            if local in expected:
                raise ValueError("Duplicate frozen output hash")
            expected[local] = code
        paths = [p for run in runs.values() for q in qids
                 for p in (run / "traces" / f"{q}.json", run / f"{q}.audit.json")]
        if {p.relative_to(root): sha256(p.read_bytes()).hexdigest() for p in paths} != expected:
            raise ValueError("Trace or lineage differs from the frozen outputs")
    support = load(root / "support.json")
    inputs = support["inputs"]
    if (support["model"] != cfg["model"] or inputs.keys() != runs.keys()
            or any(set(by_q) != qids for by_q in inputs.values())):
        raise ValueError("Unexpected support model, questions or arms")
    codes = {code for by_q in inputs.values() for lines in by_q.values() for code in lines}
    if codes != support["reviews"].keys():
        raise ValueError("Incomplete support review set")
    for item in support["reviews"].values():
        result = item["result"]
        if result["support"] not in LABELS or type(result["overreach"]) is not bool:
            raise ValueError("Invalid support verdict")
    answers = {}
    for name, run in runs.items():
        rows = read_jsonl(run / "answers.jsonl")
        answers[name] = {r["metadata"]["info_need_id"]: r for r in rows}
        if (len(rows) != len(gold) or answers[name].keys() != qids
                or {p.stem for p in (run / "traces").glob("*.json")} != qids):
            raise ValueError("Incomplete trace or submission set")
    return support, answers


def compile_report(root, gold_path=GOLD, arms=("A", "B", "C"), seed=781342):
    if len(set(arms)) != len(arms) or len(arms) < 2 or any(not a.isalnum() for a in arms):
        raise ValueError("Use at least two distinct alphanumeric arms")
    gold = read_jsonl(gold_path)
    if gold_path == GOLD and ({g["qid"] for g in gold} != {f"W17_EXT_{i:02d}" for i in range(1, 13)}
                              or any(len(g["nuggets"]) != 4 for g in gold)):
        raise ValueError("Incomplete W17 development panel")
    runs = {a: root / "run" / a for a in arms}
    cfg = load_config("configs/judge_v2.toml")["llm"]
    support, exports = audit_inputs(root, runs, gold, cfg)
    packets = build(gold, runs, seed, allow_empty=True)
    if (load(root / "key.json") != {i: p[1] for i, p in packets.items()}
            or any(doc != load(root / "masked" / f"q{i}.json") for i, (doc, _) in packets.items())):
        raise ValueError("Inconsistent masking or stale review packets")
    first, second = root / "first.json", root / "second.json"
    if first.samefile(second):
        raise ValueError("Two review files required")
    votes = score(gold, packets, load(first), load(second))
    rows, notebook, comparisons, inputs = [], [], [], []
    for i, g in enumerate(gold, 1):
        qid = g["qid"]
        doc, key = packets[str(i)]
        row, rendered, paths = dict(qid=qid), {}, {}
        checkpoint = None
        for a, run in runs.items():
            t = load(run / "traces" / f"{qid}.json")
            submitted = exports[a][qid]
            meta = submitted["metadata"]
            field = "citation" if submitted["references"] and "citation" in submitted["references"][0] else "record_id"
            if submitted != export.render(SimpleNamespace(**t), meta["team_id"], meta["submission_id"], field):
                raise ValueError(f"Trace and submitted answer differ for {a}/{qid}")
            early = digest(t["events"][:3])
            if checkpoint is not None and early != checkpoint:
                raise ValueError(f"Mismatched upstream history for {a}/{qid}")
            checkpoint = early
            ids = next(doc["answers"][alias] for alias, names in key.items() if a in names)
            stats, entry, _ = stats_for(t, t, g, a, support, cfg, votes, ids)
            sidecar = run / f"{qid}.audit.json"
            lineage = load(sidecar)["lineage"] if sidecar.exists() else None
            paths[a], costs = trace_path(t, a, lineage)
            if lineage is not None:
                entry["lineage"] = lineage
            stats.update(costs)
            stats["unsupported"] = stats["sentences"] - stats["supported"]
            stats["single_supported"] = stats["supported"] - stats["multi_supported"]
            stats["single_sentences"] = stats["sentences"] - stats["multi_sentences"]
            entry["targets"] = target_map(g, votes[a], ids, entry, paths[a], stats)
            entry["fallback"] = paths[a]["fallback"]
            row[a], rendered[a] = stats, entry
        comparisons.extend(changes(row, paths, f"{a}-{b}") for b, a in combinations(arms, 2))
        rows.append(row)
        notebook.append(dict(id=qid, question=g["question"], targets=doc["targets"], arms=rendered))
        inputs.append(dict(id=qid, question=g["question"], prefix_sha256=checkpoint, targets=[
            dict(id=fact_id(qid, n["id"]), text=n["text"], pmid=n["source_pmid"],
                 spans=n["source_span_ids"], excerpt=n.get("source_span")) for n in g["nuggets"]]))
    totals = summarize(rows, arms)
    summary = dict(totals=totals, rows=rows, pairs=compare_paths(rows, arms, totals, comparisons),
                   accounting="Logical tokens include shared calls and archived prefixes. Downstream request "
                              "seconds exclude cache hits and prefixes, sum concurrent calls, and are not wall time.")
    return dict(summary=summary, notebook=dict(questions=notebook), votes=votes,
                inputs=dict(questions=inputs), paired=comparisons)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--gold", type=Path, default=GOLD)
    parser.add_argument("--arms", nargs="+", default=["A", "B", "C"])
    parser.add_argument("--seed", type=int, default=781342)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    files = compile_report(args.root, args.gold, args.arms, args.seed)
    if not args.check:
        args.out.mkdir(parents=True, exist_ok=True)
    for name, doc in files.items():
        path = args.out / (name + ".json")
        text = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
        if args.check:
            if path.read_text() != text:
                raise ValueError(f"Stale {path}")
        else:
            path.write_text(text)
    print(json.dumps(files["summary"]["totals"]))


if __name__ == "__main__":
    main()
