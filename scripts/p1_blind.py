"""Mask the frozen W16 comparison and score two independent reads.

Only 'support' without --check calls the sentence judge. Give each fresh reader
only its own prompt.txt and packet files. Keep the key and votes outside blind/.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import random
import secrets

from medharness.cli import load_config
from medharness.evaluate import _obj, digest
from medharness.llm import LLM
from scripts import hybrid_blind as hb
from scripts.w7_eval import ask
from scripts.w9_support import LABELS, SUPPORT, material


ROOT = Path("data/p1")
OUT = Path("docs/results/p1")
GOLD = Path("/home/qiurui96/MedicalHarness/data/w16/locked/gold.jsonl")
GOLD_SHA = "e50ff07fa45ecdf67df8d47a326baf6731b123a6f69e4e3f89cde141ff4084c4"
QIDS = tuple(f"W16_EXT_{n:02}" for n in range(1, 13))
ARMS = ("STOP", "P0", "P1")
PAIRS = ("P1-STOP", "P1-P0", "P0-STOP")
PROMPT = hb.PROMPT + """
A material condition given only in a citation or excerpt earns no credit.
The answer text itself must express it, possibly across sentences in the same group.
"""


def panel():
    raw = GOLD.read_bytes()
    if sha256(raw).hexdigest() != GOLD_SHA:
        raise ValueError("Changed W16 reference")
    gold = {}
    for line in raw.splitlines():
        row = json.loads(line, object_pairs_hook=hb.unique)
        if row["qid"] in gold or [n["id"] for n in row["nuggets"]] != ["n1", "n2", "n3", "n4"]:
            raise ValueError("Invalid question or target IDs")
        gold[row["qid"]] = dict(question=row["question"], targets=[n["text"] for n in row["nuggets"]])
    if set(gold) != set(QIDS):
        raise ValueError("Incomplete W16 panel")
    return gold


def frozen():
    """Check exactly the 36 first-pass traces and both execution logs before opening gold."""
    manifest = (OUT / "outputs.sha256").read_bytes()
    run = ROOT / "run"
    traces = {q: {} for q in QIDS}
    hashes = {}

    def checked(path):
        raw = path.read_bytes()
        hashes[path] = sha256(raw).hexdigest()
        return raw

    for log in ("first.jsonl", "repeat.jsonl"):
        checked(run / log)
    for arm in ARMS:
        folder = run / arm / "traces"
        if set(folder.glob("*.json")) != {folder / f"{q}.json" for q in QIDS}:
            raise ValueError(f"Unexpected trace set for {arm}")
        for q in QIDS:
            raw = checked(folder / f"{q}.json")
            traces[q][arm] = json.loads(raw, object_pairs_hook=hb.unique)
    entries = [line.split(maxsplit=1) for line in manifest.decode().splitlines()]
    if sorted(entries) != sorted([h, str(p)] for p, h in hashes.items()):
        raise ValueError("Missing, extra or changed frozen outputs")
    gold = panel()
    for q, items in traces.items():
        for t in items.values():
            if t["qid"] != q or t["question"] != gold[q]["question"] or not isinstance(t["answer"], list):
                raise ValueError("Mismatched trace")
    return gold, traces, sha256(manifest).hexdigest()


def packets(gold, traces, nonce):
    jobs = [(q, False) for q in gold] + [(random.Random(nonce).choice(list(gold)), True)]
    batches = {}
    for reader in hb.READERS:
        rng = random.Random(nonce + reader)
        batch = batches[reader] = {}
        for q, repeat in rng.sample(jobs, len(jobs)):
            doc, mapping = hb.masked(traces[q], gold[q], rng)
            pid = "p" + digest([nonce, reader, q, repeat, doc])[:12]
            batch[pid] = (dict(id=pid, **doc), dict(qid=q, repeat=repeat, mapping=mapping))
    if any(len(b) != len(jobs) for b in batches.values()) or batches["first"].keys() & batches["second"].keys():
        raise ValueError("Mask collision")
    return batches


def sealed(prepare=False):
    gold, traces, outputs = frozen()
    private, area = ROOT / "blind_key.json", ROOT / "blind"
    nonce = secrets.token_hex(16) if prepare else hb.read(private)["nonce"]
    batches = packets(gold, traces, nonce)
    key = dict(nonce=nonce, outputs=outputs, prompt=digest(PROMPT), gold=digest(gold))
    if prepare:
        if private.exists() or (ROOT / "support.json").exists():
            raise ValueError("Existing key or support screen")
        area.mkdir(mode=0o700, exist_ok=False)
    for reader, batch in batches.items():
        folder = area / reader
        key[reader] = {pid: meta for pid, (_, meta) in batch.items()}
        if prepare:
            folder.mkdir(mode=0o700)
            (folder / "prompt.txt").write_text(PROMPT)
        if (folder / "prompt.txt").read_text() != PROMPT:
            raise ValueError("Changed prompt")
        for pid, (doc, _) in batch.items():
            hb.save(folder / f"{pid}.json", doc, check=not prepare)
        if {p.name for p in folder.iterdir()} != {"prompt.txt", *(f"{pid}.json" for pid in batch)}:
            raise ValueError("Unexpected files in reader directory")
    hb.save(private, key, check=not prepare)
    return traces, batches, digest(key)


def support(traces, seal, workers=None):
    path = ROOT / "support.json"
    cfg = load_config("configs/judge_v2.toml")["llm"]
    codes, payloads = {a: {} for a in ARMS}, {}
    for q, items in traces.items():
        for arm, trace in items.items():
            ids = codes[arm][q] = []
            for row in trace["answer"]:
                payload = material(trace, row)
                code = digest([cfg, SUPPORT, LABELS, payload])
                if payloads.setdefault(code, payload) != payload:
                    raise ValueError("Support input collision")
                ids.append(code)
    if workers is None:
        screen = hb.read(path)
    else:
        if path.exists():
            raise ValueError("Support already exists")
        llm = LLM(**cfg)

        def assess(pair):
            code, payload = pair
            props = {r+"_contributes": dict(type="boolean") for r in payload["excerpts"]}
            schema = _obj(dict(props, support=dict(type="string", enum=LABELS),
                               overreach=dict(type="boolean"), reason=dict(type="string")))
            result, usage = ask(llm, SUPPORT, payload, schema)
            return code, dict(result=result, tokens=usage["prompt"] + usage["completion"])

        with ThreadPoolExecutor(workers) as pool:
            reviews = dict(pool.map(assess, payloads.items()))
        screen = dict(seal=seal, model=cfg["model"], inputs=codes, reviews=reviews)
    hb.audit_support(screen, seal, cfg, codes, payloads)
    if workers is not None:
        hb.save(path, screen)
    return screen, payloads


def votes(batch, paths, *, partial=False):
    decisions = hb.votes(batch, paths, partial=partial)
    for items in decisions.values():
        for entry in items.values():
            for groups in entry["groups"]:
                if any(set(a) <= set(b) for i, a in enumerate(groups) for j, b in enumerate(groups) if i != j):
                    raise ValueError(f"Duplicate or nonminimal group in {entry['packet']}")
    return decisions


def compile_score(first, second):
    traces, batches, seal = sealed()
    if {p.resolve() for p in first} & {p.resolve() for p in second}:
        raise ValueError("Two independent reader files required")
    readers = {r: votes(batches[r], paths) for r, paths in zip(hb.READERS, (first, second), strict=True)}
    masks = {m["qid"]: m["mapping"] for _, m in batches["first"].values() if not m["repeat"]}
    screen, payloads = support(traces, seal)
    rows = []
    for q in traces:
        mask = {a: k for k, names in masks[q].items() for a in names}
        arms = {}
        for arm in ARMS:
            codes = screen["inputs"][arm][q]
            arms[arm] = hb.measures(q, [payloads[k] for k in codes],
                                    [screen["reviews"][k]["result"] for k in codes],
                                    [v[q, False][arm] for v in readers.values()])
        rows.append(dict(qid=q, cohort="W16", mask=mask, arms=arms))
    stats = {}
    for arm in ARMS:
        counts = [r["arms"][arm]["stats"] for r in rows]
        stats[arm] = {k: sum(c[k] for c in counts) for k in counts[0]}
    pairs = {p: {k: hb.comparison(rows, p, k) for k in ("credited", "grounded")} for p in PAIRS}
    summary = dict(arms=stats, pairs=pairs, unique_answers=sum(len(set(r["mask"].values())) for r in rows))
    stability = {r: hb.stability(review, masks) for r, review in readers.items()}
    audit = dict(seal=seal, support_hash=digest(screen), distinct_reviews=len(payloads),
                 screen_tokens=sum(d["tokens"] for d in screen["reviews"].values()),
                 readers=[[digest(hb.read(p)) for p in paths] for paths in (first, second)])
    return dict(all=summary, stability=stability, audit=audit), rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "support", "validate", "score"))
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--first", type=Path, nargs="+")
    parser.add_argument("--second", type=Path, nargs="+")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.mode == "score":
        if not (args.first and args.second):
            parser.error("Two new reads required")
        summary, rows = compile_score(args.first, args.second)
        hb.save(OUT / "summary.json", summary, args.check)
        hb.save(OUT / "readings.json", rows, args.check)
        print(json.dumps(summary["all"]["arms"]))
        return
    traces, batches, seal = sealed(prepare=args.mode == "prepare" and not args.check)
    if args.mode == "prepare":
        print("Packets per reader", len(batches["first"]), "seal", seal)
    elif args.mode == "support":
        _, payloads = support(traces, seal, None if args.check else args.workers)
        print(len(payloads), "distinct sentence and excerpt pairs")
    else:
        if not (args.first or args.second):
            parser.error("Supply at least one vote file")
        for reader in hb.READERS:
            if paths := getattr(args, reader):
                print(reader, len(votes(batches[reader], paths, partial=True)), "valid packets")


if __name__ == "__main__":
    main()
