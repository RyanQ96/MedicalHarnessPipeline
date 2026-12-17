"""Paired offline ablation of reference wording. Preserve answers, citations and model calls."""
import argparse
import json
from pathlib import Path

from medharness import alignment as al, evaluate
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from scripts.alignment_audit import DEFAULT_ARMS, controls, demo, run, summarize


def original(records):
    for info, payload, tasks in records:
        if payload is not None:
            payload = al.match_input(payload["question"], payload["reference"], [payload["reference"]], [],
                                     list(payload["sentences"].values()))
        yield info, payload, tasks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--root", type=Path, default=Path("data/astra/eval"))
    p.add_argument("--repeat", type=Path, help="Repeat C-model, literal and paired controls in a fresh directory")
    args = p.parse_args()
    old = json.loads((args.out / "audit.json").read_text())
    rules = al.demo_rubric(read_jsonl("eval/demo_gold_v2.jsonl"), read_jsonl("eval/demo_alignment.jsonl"))
    v2 = evaluate.Judge(load_config("configs/judge_v2.toml"))
    before = list(demo(args.root, DEFAULT_ARMS, rules, v2)) + list(controls(rules))
    if (old["inputs"] != digest(before) or old["protocol"] != al.PROTOCOL or old["v2"] != v2.fingerprint
            or old["verify_protocol"] != al.VERIFY_PROTOCOL):
        raise ValueError("Requires a complete matching v4 audit on the same inputs")
    if args.repeat:
        repeat(args.repeat, args.out, before, old["config"])
        return
    failures = []
    for name, records, hide in (("wording", list(original(before)), False),
                                ("noquestion", before, True), ("original_noquestion", list(original(before)), True)):
        rows = run(records, old["config"], args.out / "cache", 16, hide_question=hide)
        save(args.out, name, old, records, hide, rows)
        if any(r.get("invalid") or r.get("verify_invalid") for r in rows):
            failures.append(name)
    if failures:
        raise SystemExit(f"Invalid judgments recorded separately in {failures}. Rerun to fill missing tasks.")


def repeat(directory, root, before, cfg):
    baseline = json.loads((root / "original_noquestion.json").read_text())
    if (baseline["baseline_inputs"] != digest(before) or baseline["config"] != cfg
            or baseline["verify_protocol"] != al.VERIFY_PROTOCOL or not baseline["hide_question"]):
        raise ValueError("Repeat requires matching ablation results")
    arms = {"C-model-raw", "transfer", "literal", "challenge"}
    records = [t for t in original(before) if t[0]["arm"] in arms]
    old = [r for r in baseline["rows"] if r["arm"] in arms]
    directory.mkdir(parents=True, exist_ok=False)
    rows = run(records, cfg, directory / "cache", 6, hide_question=True)
    for a, b in zip(old, rows, strict=True):
        if (a["id"], a["raw_check"], a["evidence_keys"]) != (b["id"], b["raw_check"], b["evidence_keys"]):
            raise ValueError("Changed verification inputs")
    (directory / "repeat.json").write_text(json.dumps(rows, indent=2))
    if any(r.get("invalid") or r.get("verify_invalid") for r in rows):
        raise SystemExit("Incomplete repeat")
    print(summarize(rows))


def save(directory, name, old, after, hide, rows):
    for a, b in zip(old["rows"], rows, strict=True):
        if (a["arm"], a["id"], a["evidence_keys"]) != (b["arm"], b["id"], b["evidence_keys"]):
            raise ValueError("Changed answers or support judgments")
    stats = summarize(rows)
    out = dict(old, inputs=digest([hide, after]), hide_question=hide, baseline_inputs=old["inputs"], rows=rows, stats=stats)
    (directory / (name + ".json")).write_text(json.dumps(out, indent=2))
    for k, v in stats.items():
        print(name, k, v["valid"], v.get("answer_quote_pos_neg", v.get("answer_quote")), v.get("grounded_quote"))


if __name__ == "__main__":
    main()
