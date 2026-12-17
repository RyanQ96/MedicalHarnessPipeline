"""Offline Demo intervention at the W4 Writer boundary. Run as python -m scripts.oracle_experiment."""
import argparse
import copy
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import adaptive, evaluate, export, focus
from medharness.cli import git_state, load_config, load_questions
from medharness.oracle_repair import repair_dropped
from medharness.pipeline import Harness, State
from scripts.oracle_inputs import _position, load_docs, load_inputs


def cost(spans):
    return sum(len(sp["text"]) + 15 for sp in spans)


def window(qid, question, plan, docs, lines):
    """Keep only visible spans; no old drafts or verification-only citations."""
    spans = {sp["id"]: sp for sp in lines}
    if not spans or len(spans) != len(lines) or any(sp["key"] not in docs for sp in lines):
        raise ValueError(f"Invalid window for {qid}")
    s = State(qid, question, plan=plan, docs=docs, spans=spans, evidence=list(spans))
    s.log("select", time.time(), spans=list(spans), chars=cost(lines),
          pool=list(dict.fromkeys(sp["key"] for sp in lines)))
    return s


def inject(h, b, required):
    """Keep B's length cap and order. Reserve exact missing lines and fill from B in order."""
    lines = [b.spans[i] for i in b.evidence]
    budget = cost(lines)
    # An abstract can repeat the full-text line verbatim. Don't flag its location to the Writer.
    visible = {(x["key"], x["text"]): x for x in lines}
    reserved = [visible.get((x["key"], x["text"]), x) for x in required]
    chosen = {x["id"] for x in reserved}
    remaining = budget - cost(reserved)
    if remaining < 0:
        raise ValueError("Required evidence exceeds B window")
    if chosen <= set(b.evidence):
        return lines
    for sp in lines:
        if sp["id"] not in chosen and cost([sp]) <= remaining:
            chosen.add(sp["id"])
            remaining -= cost([sp])
    result = [x for d in b.docs.values() for x in h.spans_of(d) if x["id"] in chosen]
    if len(result) != len(chosen) or cost(result) > budget:
        raise ValueError("Invalid contextual evidence")
    return result


def window_hash(kind, s):
    keys = {s.spans[i]["key"] for i in s.evidence}
    headers = {k: [d["title"], d["year"], (d.get("authors") or [""])[0]]
               for k, d in s.docs.items() if k in keys}
    return evaluate.digest([s.qid, kind, s.question, headers, [s.spans[i] for i in s.evidence]])


def matched_context(c, f):
    """Expand the compact window only within its own papers, preserving direct line order."""
    papers = list(dict.fromkeys(c.spans[k]["key"] for k in c.evidence))
    lines = [f.spans[i] for i in f.evidence if f.spans[i]["key"] in papers and f.spans[i]["view"] != "title"]
    lines.sort(key=lambda sp: (int(sp["key"]), _position(sp["id"])))
    if [sp for sp in lines if sp["id"] in c.spans] != [c.spans[i] for i in c.evidence]:
        raise ValueError("Context does not preserve the exact direct lines in order")
    return window(c.qid, c.question, c.plan, {k: c.docs[k] for k in papers}, lines)


def windows(h, trace, source):
    kind = next(e["kind"] for e in trace["events"] if e["stage"] == "route")
    ids = next(e["spans"] for e in reversed(trace["events"]) if e["stage"] == "select")
    lines = [trace["spans"][i] for i in ids]
    base = (trace["qid"], trace["question"], trace["plan"])
    a = window(*base, {x["key"]: trace["docs"][x["key"]] for x in lines}, lines)
    docs = load_docs(h, source)
    b = State(*base, docs=docs)
    focus.read_window(h, b, list(docs), kind, h.cfg["focus"])
    c = window(*base, docs, source["spans"])
    f = window(*base, docs, inject(h, b, source["spans"]))
    # Additional control: restrict to available sample papers without the alternative sources.
    b0 = State(*base, docs={k: docs[k] for k in source["pmids"]})
    focus.read_window(h, b0, list(b0.docs), kind, h.cfg["focus"])
    return kind, {"A": a, "B": b, "C": c, "F": f, "B0": b0, "G": matched_context(c, f)}


def validate(s, cfg):
    if (not s.answer or any(e.get("verifier_unavailable") or e.get("verdict", {}).get("status") == "unavailable"
            or e.get("error") or (e.get("usage") or {}).get("finish") == "length" for e in s.events)
            or any(not a["spans"] or not set(a["spans"]) <= set(s.evidence) for a in s.answer)
            or len(s.answer) > cfg["focus"]["max_sentences"] or export.verbatim_issues(s)):
        raise ValueError(f"Failed checks for {s.qid}")
    row = export.render(s, cfg["team_id"], cfg["submission_id"], cfg["export"]["citation_field"])
    if export.audit([row])["warnings"]:
        raise ValueError(f"Invalid export for {s.qid}")
    return row


def branch(h, s, kind, repair):
    """A raw draft, its exact verified counterpart and an optional additive repair."""
    draft = focus.compose(h, s, kind, h.cfg["focus"])
    if not draft:
        raise ValueError(f"Empty or failed Writer for {s.qid}")
    s.answer = draft
    raw = copy.deepcopy(s)
    h.verify(s)
    # A previous draft would leak evidence into the Oracle condition when <2 sentences survive.
    adaptive.reconcile(h, s, [], preserve_order=True, limit=h.cfg["focus"]["max_sentences"])
    if s.events[-1]["verifier_unavailable"]:
        raise RuntimeError(f"Unavailable verifier for {s.qid}")
    corrected = None
    if repair:
        corrected = repair_dropped(h, copy.deepcopy(s), raw.answer, visible=raw.evidence)
        keep = iter(corrected.answer)
        if not all(any(x == old for x in keep) for old in s.answer):
            raise ValueError("Repair changed accepted text or citations")
    return s, raw, corrected


def save(out, name, states, cfg):
    path = out / name
    (path / "traces").mkdir(parents=True, exist_ok=False)
    rows = []
    for s in states:
        rows.append(validate(s, cfg))
        data = dict(vars(s), cost=s.cost(), verbatim_issues=[])
        (path / "traces" / f"{s.qid}.json").write_text(json.dumps(data, ensure_ascii=False))
    (path / "answers.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(name, "answer sentences", [len(s.answer) for s in states], flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", type=Path, default=Path("data/w4/v12"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    cfg = load_config("configs/w4_focus.toml")
    if cfg != json.loads((args.base / "manifest.json").read_text())["config"]:
        raise ValueError("W4 configuration changed")
    h = Harness({k: v for k, v in cfg.items() if k not in ("dense", "rerank")})
    sources, _ = load_inputs(h.pubmed, h.pmc)
    questions = dict(load_questions("eval/demo_questions.jsonl"))
    if questions.keys() != sources.keys():
        raise ValueError("Unexpected Demo IDs")
    prepared, hashes = {}, {}
    for qid, question in questions.items():
        t = json.loads((args.base / "traces" / f"{qid}.json").read_text())
        if (t["qid"], t["question"]) != (qid, question):
            raise ValueError(f"Stale checkpoint for {qid}")
        prepared[qid] = windows(h, t, sources[qid])
        kind, states = prepared[qid]
        hashes[qid] = {k: window_hash(kind, s) for k, s in states.items()}
    args.out.mkdir(parents=True, exist_ok=False)
    manifest = dict(offline_only=True, config=cfg, base=str(args.base), git=git_state(), workers=args.workers, windows=hashes)
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=2))
    cache = {}

    def one(qid):
        kind, states = prepared[qid]
        key = hashes[qid][name]
        if key not in cache:
            cache[key] = branch(h, states[name], kind, name in ("A", "C"))
        return cache[key]

    with ThreadPoolExecutor(args.workers) as pool:
        for name in ("C", "A", "B", "F", "B0", "G"):
            final, raw, fixed = zip(*pool.map(one, questions))
            save(args.out, name, final, cfg)
            if name in ("A", "C"):
                save(args.out, "D" if name == "C" else "Araw", raw, cfg)
                save(args.out, "E" if name == "C" else "Arepair", fixed, cfg)


if __name__ == "__main__":
    main()
