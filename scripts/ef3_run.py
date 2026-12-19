"""Development probes. Expose only the pre-answer checkpoint to the evidence planner."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace

from medharness import evidence_first, late_realization
from medharness.cli import load_config
from medharness.llm import LLM
from medharness.pipeline import State
from scripts.w13_controls import checked_save, preflight


CASES = ("W17_EXT_01", "W17_EXT_11", "EF2_EXT_03", "EF2_EXT_06")


def checkpoint(qid):
    root = Path("data/ef" if qid.startswith("W17") else "data/ef2")
    name = root / "run/C/traces" / f"{qid}.json"
    expected = {path: code for code, path in (x.split() for x in (root / "outputs.sha256").read_text().splitlines())}
    raw = name.read_bytes()
    if sha256(raw).hexdigest() != expected[str(name)]:
        raise ValueError("Changed input")
    trace = json.loads(raw)
    events = trace["events"][:3]
    ids = events[2]["spans"]
    keys = set(events[2]["pool"]) | {trace["spans"][sid]["key"] for sid in ids}
    # Only immutable PubMed metadata, abstract and exact initial snippets. Drop
    # later passages, retrieval scores, generated candidates and decisions.
    docs = {k: {field: trace["docs"][k].get(field) for field in
                ("key", "pmid", "pmcid", "title", "year", "abstract", "authors", "journal")}
            for k in keys}
    # Validate selected full-text lines against their exact archived passages.
    # Keep only the selected text for the standard verbatim export check.
    for sid in ids:
        sp = trace["spans"][sid]
        if sp["view"] != "fulltext":
            continue
        key = sp["key"]
        passage_id = sid.rsplit(".s", 1)[0]
        original = trace["docs"][key]["passages"][passage_id]["text"]
        if not sp["text"] or sp["text"] not in original:
            raise ValueError(f"Missing original passage for {sid}")
        docs[key].setdefault("passages", {})[sid] = {"text": sp["text"]}
    return State(qid, trace["question"], events=events, docs=docs, plan=events[0]["plan"],
                 spans={i: trace["spans"][i] for i in ids}, evidence=list(ids))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--separate-reports", action="store_true")
    args = parser.parse_args()
    out = args.out
    for arm in "XL":
        (out / arm / "traces").mkdir(parents=True, exist_ok=False)
    cfg = load_config("configs/w15_recheck.toml")
    if args.separate_reports:
        cfg["separate_reports"] = True
    preflight(cfg)
    h = SimpleNamespace(llm=LLM(**cfg["llm"]), cfg=cfg)

    def one(qid):
        s = checkpoint(qid)
        labels, verified, gaps = evidence_first.plan(h, s)
        rows = {}
        for a in "XL":
            branch = deepcopy(s)
            branch.answer = late_realization.realize(h, branch, deepcopy(verified), rewrite=a == "L")
            if [r["spans"] for r in branch.answer] != [[v["result"], *v["context"]] for v in verified.values()]:
                raise ValueError("Changed finding identities")
            rows[a] = checked_save(out / a, branch, cfg)
            path = out / a / "traces" / f"{qid}.json"
            trace = json.loads(path.read_bytes())
            trace.update(verified=verified, gaps=gaps, requirements=labels)
            path.write_text(json.dumps(trace, ensure_ascii=False))
        print("Saved", qid, len(verified), len(labels), sum(bool(g["ids"]) for g in gaps), flush=True)
        return rows

    with ThreadPoolExecutor(4) as workers:
        rows = list(workers.map(one, CASES))
    for a in "XL":
        (out / a / "answers.jsonl").write_text("".join(json.dumps(r[a]) + "\n" for r in rows))


if __name__ == "__main__":
    main()
