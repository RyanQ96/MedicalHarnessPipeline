"""Offline checklist and evidence audit. Run from repo root with python -m scripts.alignment_audit."""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from medharness import alignment as al, evaluate, export
from medharness.cli import load_config
from medharness.evaluate import digest, read_jsonl
from medharness.llm import LLM
from scripts.coverage_controls import cases

DEFAULT_ARMS = [f"{condition}-{writer}-raw" for condition in "CGA" for writer in ("model", "base1", "base2")]


def reviewed_sentences(answer, trace):
    """Reconstruct citation identifiers to prevent borrowing pooled excerpts."""
    meta = answer["metadata"]
    if (meta["info_need"] != trace["question"] or meta["info_need_id"] != trace["qid"]
            or len(trace["answer"]) != len(answer["sentences"]) or trace.get("verbatim_issues")):
        raise ValueError("Answer/trace mismatch or nonverbatim citation")
    refs = al.index(answer["references"], "reference_id") if answer["references"] else {}
    tasks = []
    for i, sentence in enumerate(trace["answer"], 1):
        entry = answer["sentences"][i-1][f"sentence{i}"]
        if entry["text"] != sentence["text"]:
            raise ValueError("Stale sentence")
        spans = [trace["spans"][sid] for sid in sentence["spans"]]
        links = [refs[r] for r in entry["supported_citations"]]
        for span in spans:
            source = export.record_id(trace["docs"][span["key"]])
            if not any(r.get("record_id", r.get("citation")) == source and span["text"] in r["ref_excerpt"]
                       for r in links):
                raise ValueError("Trace span unavailable in this sentence's submitted citations")
        tasks.append(dict(claim=entry["text"], excerpts=[sp["text"] for sp in spans]))
    return tasks


def demo(root, arms, rules, v2):
    gold = al.index(read_jsonl("eval/demo_gold_v2.jsonl"), "qid")
    for arm in arms:
        folder = root / arm
        rows = read_jsonl(folder / "answers.jsonl")
        if len(rows) != len(gold) or {a["metadata"]["info_need_id"] for a in rows} != gold.keys():
            raise ValueError("Incomplete Demo")
        for answer in rows:
            q = answer["metadata"]["info_need_id"]
            trace = json.loads((folder / "traces" / f"{q}.json").read_text())
            old = json.loads((folder / "judge_v2" / f"{q}.json").read_text())
            if (old["answer_hash"] != digest(answer) or old["gold_hash"] != digest(gold[q])
                    or old["protocol"] != v2.fingerprint or trace["question"] != gold[q]["question"]):
                raise ValueError("Stale v2 result")
            tasks = reviewed_sentences(answer, trace)
            texts = [t["claim"] for t in tasks]
            supported = {nid for c in old["claims"] if c["supported"] for nid in c["nuggets"]}
            matched = {nid for c in old["claims"] for nid in c["nuggets"]}
            for n in gold[q]["nuggets"]:
                nid = n["id"]
                payload = al.match_input(**rules[q, nid], sentences=texts)
                yield dict(arm=arm, qid=q, id=nid, v2=nid in supported, v2_match=nid in matched,
                           answer_hash=digest(answer)), payload, tasks


def controls(rules):
    for arm, path in (("challenge", "eval/alignment_controls.jsonl"), ("transfer", "eval/alignment_transfer.jsonl")):
        for row in read_jsonl(path):
            payload = al.match_input(**{k: row[k] for k in ("question", "nugget", "atoms", "optional", "sentences")})
            yield dict(arm=arm, id=row["pair_id"], expected=row["expected"]), payload, []
    for r in read_jsonl("eval/judge_v2_cases.jsonl"):
        spec = rules[r["qid"], r["nugget_id"]]
        if spec["nugget"] != r["nugget"] or spec["question"] != r["question"]:
            raise ValueError("Stale legacy case")
        yield (dict(arm="legacy", id=r["case_id"], expected=r["expected_match"]),
               al.match_input(**spec, sentences=[r["claim"]]), [])
    for r in read_jsonl("eval/judge_contrasts.jsonl"):
        meta = dict(arm="contrast-" + r["task"], id=r["pair_id"], expected=r["expected"])
        if r["task"] == "match":
            yield meta, al.match_input(r["question"], r["nugget"], [r["nugget"]], [], [r["claim"]]), []
        else:
            yield meta, None, [dict(claim=r["claim"], excerpts=r["excerpts"])]
    for (q, nid), spec in rules.items():
        yield dict(arm="literal", qid=q, id=nid, expected=True), al.match_input(
            **spec, sentences=[spec["nugget"]]), []
    dev = [g for p in sorted(Path("eval").glob("dev_*_gold.jsonl")) for g in read_jsonl(p)]
    for g, answer in cases(dev):
        n, = g["nuggets"]
        arm = g["qid"].rsplit("_", 1)[1]
        sentences = [s[f"sentence{i}"]["text"] for i, s in enumerate(answer["sentences"], 1)]
        tasks = [dict(claim=t, excerpts=[r["ref_excerpt"]])
                 for t, r in zip(sentences, answer["references"], strict=True)]
        yield (dict(arm=arm, id=g["qid"], expected=arm == "present"),
               al.match_input(g["question"], n["text"], [n["text"]], [], sentences), tasks)


def run(records, cfg, directory, workers, *, hide_question=False):
    llm = LLM(**cfg)
    directory.mkdir(parents=True, exist_ok=True)
    pending, lookup = {}, []

    def key(kind, payload):
        protocol = al.VERIFY_PROTOCOL if kind == "verify" else al.PROTOCOL
        k = digest([protocol, cfg, kind, payload])
        pending[k] = kind, payload
        return k

    for info, payload, tasks in records:
        lookup.append((info, key("match", payload) if payload else None, [key("support", t) for t in tasks]))

    def one(k):
        if (directory / f"{k}.json").exists():
            return evaluate._canonical_judgment(directory, k, None)["value"]
        kind, payload = pending[k]
        fn = {"match": al.match, "support": al.support, "verify": al.verify}[kind]
        try:
            value = fn(llm, payload)
        except ValueError:
            # One fresh attempt for malformed output. Never convert an error to a negative.
            try:
                value = al.match(llm, payload, retry=True) if kind == "match" else fn(llm, payload)
                value["retry"] = True
            except ValueError as exc:
                print("INVALID", k, str(exc), flush=True)
                return dict(error=str(exc))
        return evaluate._canonical_judgment(directory, k, dict(key=k, value=value))["value"]

    print("Unique inputs", len(pending), "model", llm.model, "protocol", al.PROTOCOL, flush=True)
    with ThreadPoolExecutor(workers) as pool:
        outputs = dict(zip(pending, pool.map(one, pending), strict=True))
    # Independent whole-answer check including contradictions. A second pass
    # restricted to supported sentences prevents borrowing an unrelated excerpt.
    verification = {}
    existing = set(outputs)
    for info, m, keys in lookup:
        if not m or any("error" in outputs[k] for k in keys):
            continue
        payload = pending[m][1]
        full_input = al.verify_input(payload)
        eligible = [outputs[k] for k in keys] if keys else None
        support_input = al.verify_input(payload, eligible)
        if hide_question:
            del full_input["question"], support_input["question"]
        all_key = key("verify", full_input)
        support_key = key("verify", support_input)
        verification[m, tuple(keys)] = all_key, support_key
    new = [k for k in pending if k not in existing]
    print("Independent checks", len(new), al.VERIFY_PROTOCOL, flush=True)
    with ThreadPoolExecutor(workers) as pool:
        outputs.update(zip(new, pool.map(one, new), strict=True))
    rows = []
    for info, m, keys in lookup:
        needs_support = bool(keys) or "answer_hash" in info
        result, evidence = outputs.get(m), [outputs[k] for k in keys]
        row = dict(info, match_key=m, evidence_keys=keys)
        if any("error" in x for x in ([result] if m else []) + evidence):
            row.update(invalid=True)
        elif m and needs_support:
            row.update(al.combine(result, evidence))
        elif m:
            row.update(full=result["match"] == "full", located=result["match"] == "full" and result["anchored"])
        else:
            row.update(located=evidence[0]["decision"] and evidence[0]["anchored"])
        if (m, tuple(keys)) in verification:
            a, b = verification[m, tuple(keys)]
            row.update(raw_check=a, supported_check=b)
            if "error" in outputs[a] or "error" in outputs[b]:
                row["verify_invalid"] = True
            else:
                verified = outputs[a]["decision"] and outputs[a]["anchored"]

                def cited(k):
                    # The answer quote must be real. Copying a word from the
                    # checklist is a separate diagnostic of output formatting.
                    out = outputs[k]
                    quote = out.get("quote", "").strip()
                    return bool(out["decision"] and quote and any(quote in t for t in pending[k][1]["premise"]))

                row.update(verified=verified, answer_quote=cited(a), decision=outputs[a]["decision"])
                if needs_support:
                    row["grounded"] = verified and outputs[b]["decision"] and outputs[b]["anchored"]
                    row["grounded_quote"] = cited(a) and cited(b)
        rows.append(row)
    return rows


def summarize(rows):
    stats = {}
    for arm in dict.fromkeys(r["arm"] for r in rows):
        group = [r for r in rows if r["arm"] == arm]
        valid = [r for r in group if not r.get("invalid")]
        tally = dict(total=len(group), valid=len(valid))
        for field in ("v2_match", "v2", "full", "located", "covered"):
            if valid and field in valid[0]:
                tally[field] = sum(r[field] for r in valid)
        if group and "expected" in group[0]:
            for label, y in [("pos", True), ("neg", False)]:
                items = [r for r in valid if r["expected"] is y]
                tally[label] = [sum(r["located"] for r in items), len(items)]
        checked = [r for r in group if "verified" in r]
        if checked:
            tally["checks"] = len(checked)
            for field in ("decision", "verified", "answer_quote"):
                tally[field] = sum(r[field] for r in checked)
            if "grounded" in checked[0]:
                tally["grounded"] = sum(r["grounded"] for r in checked)
                tally["grounded_quote"] = sum(r["grounded_quote"] for r in checked)
            if "expected" in checked[0]:
                for field in ("verified", "answer_quote"):
                    tally[field + "_pos_neg"] = [sum(r[field] for r in checked if r["expected"] is y)
                                                  for y in (True, False)]
        stats[arm] = tally
    return stats


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--config", default="configs/judge_v2.toml")
    p.add_argument("--root", type=Path, default=Path("data/astra/eval"))
    p.add_argument("--arms", nargs="*", default=DEFAULT_ARMS)
    p.add_argument("--workers", type=int, default=16)
    p.add_argument("--skip-controls", action="store_true")
    args = p.parse_args()
    if len(set(args.arms)) != len(args.arms):
        p.error("Duplicate arm")
    cfg = load_config(args.config)["llm"]
    v2 = evaluate.Judge(load_config("configs/judge_v2.toml"))
    rules = al.demo_rubric(read_jsonl("eval/demo_gold_v2.jsonl"), read_jsonl("eval/demo_alignment.jsonl"))
    records = list(demo(args.root, args.arms, rules, v2))
    if not args.skip_controls:
        records.extend(controls(rules))
    rows = run(records, cfg, args.out / "cache", args.workers)
    stats = summarize(rows)
    result = dict(protocol=al.PROTOCOL, verify_protocol=al.VERIFY_PROTOCOL, v2=v2.fingerprint, config=cfg, calibrated=False,
                  inputs=digest(records), stats=stats, rows=rows)
    (args.out / "audit.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(stats, indent=1))
    if any(r.get("invalid") or r.get("verify_invalid") for r in rows):
        raise SystemExit("Invalid judgments recorded separately. Rerun to fill missing tasks.")


if __name__ == "__main__":
    main()
