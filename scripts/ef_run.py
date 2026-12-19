"""Test initial prose and its citations separately on signed, pre-composition inputs."""
from argparse import ArgumentParser
from copy import copy, deepcopy
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
from time import monotonic
from unittest.mock import patch

from medharness import adaptive, reconsider, registry
from medharness.cli import load_config
from medharness.pipeline import Harness, State
from scripts.w9_run import questions
from scripts.w13_controls import batch, checked_save, preflight
from scripts.w14_run import share_checks
from scripts.w18_run import prefix

ARMS = "ABC"
ORDERS = tuple(permutations(ARMS))
RECONCILE = adaptive.reconcile


def audit_reconcile(h, s, original, **kwargs):
    # Mirror registry normalization at its actual boundary. Record the chosen key,
    # including late claims that would have been hidden by an identical draft.
    groups = {}
    for source, rows in (("D", original), ("A", s.answer)):
        for index, raw in enumerate(rows, 1):
            row = registry.with_identifier(s, registry.restore_units(s, raw))
            key = (row["text"], tuple(row["spans"]))
            groups.setdefault(key, []).append(f"{source}{index}")
    before = len(s.events)
    result = RECONCILE(h, s, original, **kwargs)
    sent = [e["sentence_id"] for e in s.events[before:] if e["stage"] == "claim_decision"]
    if sent != [ids[0] for ids in groups.values()]:
        raise ValueError("Reconstructed unique keys differ from the actual claim checks")
    if h.cfg.get("draft_ablation") and any(x.startswith("D") for x in sent):
        raise ValueError("Early claim entered a late-only path")
    h.lineage.append([dict(origins=ids, checked=ids[0], text=text, spans=spans)
                      for (text, spans), ids in groups.items()])
    return result


def mounted_config(repo):
    cfg = load_config("configs/w15_recheck.toml")
    if cfg["policy"]["max_rounds"] or "report_identity" in cfg:
        raise ValueError("Expected the unmodified W18 A1 research configuration")
    for section, keys in (("paths", ("pubmed_index", "pmc_index")),
                          ("dense", ("path", "query_model")), ("rerank", ("path",))):
        for key in keys:
            path = (repo / cfg[section][key]).resolve(strict=True)
            cfg[section][key] = str(path)
    return cfg


def source(root, digests, name):
    key = "run/" + name
    data = (root / key).read_bytes()
    if sha256(data).hexdigest() != digests[key]:
        raise ValueError("Changed replay input " + key)
    return json.loads(data)


def finish(h, s, arm, fresh=False):
    h.lineage = []
    start = monotonic()
    if fresh and arm != "C":
        h.compose(s)
    h.finish_initial(*h.from_draft(s))
    reconsider.run(h, s)
    seconds = round(monotonic() - start, 3)
    if arm != "A":
        marker, = [e for e in s.events if e["stage"] == "draft_ablation"]
        if marker["arm"] != arm or any(e["stage"] == "claim_decision"
                                       and e["sentence_id"].startswith("D") for e in s.events):
            raise ValueError(f"Unexpected draft path {arm}/{s.qid}")
    return dict(seconds=seconds, lineage=h.lineage)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--repo", type=Path, required=True, help="read-only corpus and W17 archive repository")
    p.add_argument("--input", type=Path, required=True, help="extracted run/input and run/A/traces")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--timing", action="store_true", help="separate live post-selection A/C timing sample")
    args = p.parse_args()
    archive = args.repo / "data/w17"
    args.questions = archive / "locked/questions.jsonl"
    if sha256(args.questions.read_bytes()).hexdigest() != "65475edaad6c9dd5c2671fb4eae5397adcbe9ff4ca9458004fc13dac5c7da9a1":
        raise ValueError("Different question panel")
    inputs = questions(args.questions)
    digests = {key: sig for sig, key in (line.split() for line in
               (archive / "trace-digests.sha256").read_text().splitlines())}
    cfg = mounted_config(args.repo)
    preflight(cfg)
    base = Harness(cfg)
    configs = {a: cfg if a == "A" else dict(cfg, draft_ablation=a) for a in ARMS}

    def start(item):
        qid, question = item
        initial = source(args.input, digests, "input/" + qid + ".json")
        if initial["question"] != question or initial["qid"] != qid or initial["answer"]:
            raise ValueError("Not an initial selection")
        return initial

    def paired(item):
        qid, _ = item
        initial = start(item)
        history = source(args.input, digests, "A/traces/" + qid + ".json")
        draft = prefix(initial, history, "A", 1)
        rows = {}
        for a in ORDERS[inputs.index(item) % len(ORDERS)]:
            h = copy(base)
            h.cfg = configs[a]
            s = State(**deepcopy(initial)) if a == "C" else deepcopy(draft)
            meta = finish(h, s, a)
            rows[a] = checked_save(args.out / a, s, h.cfg)
            (args.out / a / (qid + ".audit.json")).write_text(json.dumps(meta))
            print("Saved", qid, a, len(s.answer), meta["seconds"], flush=True)
        return rows

    if args.timing:
        # No application request sharing. Recompose A. Keep the same first window.
        args.out.mkdir(parents=True, exist_ok=False)
        for r in range(2):
            for i, item in enumerate(inputs[:2]):
                for a in ("AC" if (i+r) % 2 == 0 else "CA"):
                    path = args.out / f"{a}{r+1}"
                    (path / "traces").mkdir(parents=True, exist_ok=True)
                    h = copy(base)
                    h.cfg = configs[a]
                    s = State(**start(item))
                    timing = finish(h, s, a, fresh=True)
                    checked_save(path, s, h.cfg)
                    (path / (s.qid + ".json")).write_text(json.dumps(timing))
                    print("Timed", r+1, s.qid, a, timing["seconds"], flush=True)
        return
    with patch.object(adaptive, "reconcile", audit_reconcile), share_checks(include_compose=True) as counts:
        batch(args, inputs, configs, paired)
    (args.out / "cache.json").write_text(json.dumps(counts))


if __name__ == "__main__":
    main()
