"""Materialize de-identified P4a inputs from the three original STOP archives only."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from scripts import p1_checkpoint, p2_checkpoint, p3_checkpoint

ROOT = Path("data/p4a")
OUT = Path("docs/results/p4a")


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


def save(file, raw, check):
    if check:
        if file.read_bytes() != raw:
            raise ValueError(str(file))
    else:
        with file.open("xb") as sink:
            sink.write(raw)


def make_input(question, row, spans, proposals):
    # Construct the join before redaction. Every auxiliary proposal must share a
    # declared result line with an exact record of the current sentence.
    key = (row["text"], frozenset(row["spans"]))
    papers = {spans[i]["key"] for i in key[1]}
    results = set()
    for value, ids in proposals:
        if key == (value["text"], frozenset(value["spans"])):
            results.update(ids)
    alternatives = set()
    if len(papers) == 1:
        for value, ids in proposals:
            if (value["text"] != row["text"] and results.intersection(ids)
                    and {spans[i]["key"] for i in value["spans"]} == papers):
                alternatives.add(value["text"])
    lines = {i: spans[i]["text"] for i in key[1] if spans[i]["view"] != "title"}
    return dict(question=question, sentence=row["text"], single=len(papers) == 1,
                evidence=lines, proposals=sorted(alternatives))


def build():
    records, key = {}, {}
    for k, (ckpt, w) in enumerate(((p1_checkpoint, 16), (p2_checkpoint, 14), (p3_checkpoint, 12)), 1):
        root = Path(f"data/p{k}/checkpoint")
        hashes = p1_checkpoint.hashes(Path(f"docs/results/p{k}/freeze.sha256"))
        audit_file = root / "audit.json"
        manifest = json.loads(p1_checkpoint.checked_bytes(audit_file, hashes[str(audit_file)]))
        names = manifest["source_sha256"]["traces"]
        archived = Path(f"/home/qiurui96/MedicalHarness/data/w{w}")
        for trace in ckpt.traces(archived, names):
            opts = [(e["candidate"], e["result_ids"]) for e in trace["events"]
                    if e["stage"] in ("report_check", "study_check") and e.get("candidate") and e.get("result_ids")]
            for j, row in enumerate(trace["answer"], 1):
                args = (trace["question"], row, trace["spans"])
                x = make_input(*args, opts)
                if x != make_input(*args, opts[::-1]):
                    raise ValueError("Order dependence")
                tag = digest(x)
                if records.setdefault(tag, x) != x:
                    raise ValueError("Hash collision")
                key.setdefault(tag, []).append([k, trace["qid"], j])
    if sum(map(len, key.values())) != 268:
        raise ValueError("Unexpected census size")
    return records, key


if __name__ == "__main__":
    ap = ArgumentParser()
    ap.add_argument("--check", action="store_true")
    opts = ap.parse_args()
    inputs, lookup = build()
    save(ROOT / "inputs.json", encode(inputs), opts.check)
    save(ROOT / "lookup.json", encode(lookup), opts.check)
    print("Sealed 268 sentence positions")
