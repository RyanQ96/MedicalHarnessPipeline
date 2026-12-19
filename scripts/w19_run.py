"""Paired claim checks from a fixed, question-only study panel and a W16 regression."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from copy import copy, deepcopy
from hashlib import sha256
import json
from pathlib import Path

from medharness import claims, index
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import Harness, State
from scripts.w9_run import questions
from scripts.w13_controls import checked_save, preflight
from scripts.w14_run import share_checks
from scripts.w19_history import traces

ARMS = "AMIP"


def config(arm, independent=False):
    cfg = load_config("configs/w15_recheck.toml")
    if arm == "A":
        return cfg
    if arm not in ("M", "I", "P"):
        raise ValueError("Unknown verification arm")
    modes = ("attribution", "methods") if independent else ("metadata", "preserve")
    return dict(cfg, report_identity=dict(mode=modes[0] if arm == "M" else modes[1], percent_decimal=arm == "P"))


def fixed_inputs(folder, h):
    manifest = json.loads((folder/"manifest.json").read_text())
    for name in ("questions.jsonl", "fixed.jsonl"):
        if sha256((folder/name).read_bytes()).hexdigest() != manifest["sha256"][name]:
            raise ValueError("Changed input file")
    fixed = [json.loads(r) for r in (folder/"fixed.jsonl").read_text().splitlines()]
    result = []
    for (qid, question), f in zip(questions(folder/"questions.jsonl"), fixed, strict=True):
        if f.keys() != {"qid", "items"} or qid != f["qid"] or len(f["items"]) != 2:
            raise ValueError("Unexpected question pair")
        s = State(qid, question, answer=f["items"])
        for r in s.answer:
            sid, = r["spans"]
            pmid = sid.split("#")[0]
            doc = h._doc(h.pubmed.get("pmid", pmid))
            if doc["pmid"] != pmid or pmid in s.docs:
                raise ValueError("Expected two separate indexed papers")
            s.docs[pmid] = doc
            for sp in h.spans_of(doc):
                if sp["view"] == "abstract":
                    s.spans[sp["id"]] = sp
                    s.evidence.append(sp["id"])
            if (sid not in s.spans or set(r) != {"text", "spans"} or not r["text"].strip()):
                raise ValueError("Invalid input claim")
        result.append(s)
    if len(result) != 6:
        raise ValueError("Incomplete panel")
    return result


def regression():
    t, = [t for _, t in traces(16, "A") if t["qid"] == "W16_EXT_06"]
    selection, writer = t["events"][17], t["events"][29]
    if selection["stage"] != "select" or writer["stage"] != "focus_write":
        raise ValueError("W16 checkpoint changed")
    spans = {i: t["spans"][i] for i in selection["spans"]}
    docs = {k: dict(t["docs"][k], passages={}) for k in {sp["key"] for sp in spans.values()}}
    return State(t["qid"], t["question"], docs=docs, spans=spans, evidence=list(spans),
                 events=[e for e in t["events"][:29] if e["stage"] == "result_memory"],
                 answer=writer["answer"][:4])


def run(out, base, panel, independent=False):
    for arm in "F" + ARMS:
        (out/arm/"traces").mkdir(parents=True, exist_ok=False)

    def one(item):
        n, state = item
        rows = {"F": checked_save(out/"F", state, base.cfg)}
        for a in ARMS[n % 4:] + ARMS[:n % 4]:
            s = deepcopy(state)
            h = copy(base)
            h.cfg = config(a, independent)
            items = {f"A{i}": row for i, row in enumerate(s.answer, 1)}
            results = claims.check(h, s, items, LLM(**h.cfg["verifier"]))
            s.answer = [r for r in results.values() if r]
            s.events = s.events[len(state.events):]
            rows[a] = checked_save(out/a, s, h.cfg)
        print("Saved", state.qid, flush=True)
        return rows

    with share_checks() as counts, ThreadPoolExecutor(4) as workers:
        answers = list(workers.map(one, enumerate(panel)))
    for arm in "F" + ARMS:
        (out/arm/"answers.jsonl").write_text("".join(json.dumps(r[arm]) + "\n" for r in answers))
    (out/"cache.json").write_text(json.dumps(counts))


def main():
    p = ArgumentParser()
    p.add_argument("--inputs", type=Path, default=Path("data/w19/heldout"))
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--independent", action="store_true", help="W19B independent attribution check")
    args = p.parse_args()
    h = Harness.__new__(Harness)
    h.cfg = config("A")
    preflight(h.cfg)
    h.llm = LLM(**h.cfg["llm"])
    h.pubmed = index.pubmed(h.cfg["paths"]["pubmed_index"])
    h.pmc = index.pmc(h.cfg["paths"]["pmc_index"])
    panel = fixed_inputs(args.inputs, h)
    prefix = "W19B" if args.independent else "W19"
    if [s.qid for s in panel] != [f"{prefix}_EXT_{i:02}" for i in range(1, 7)]:
        raise ValueError("Panel does not match requested experiment")
    run(args.out/"regression", h, [regression()], args.independent)
    run(args.out/"run", h, panel, args.independent)


if __name__ == "__main__":
    main()
