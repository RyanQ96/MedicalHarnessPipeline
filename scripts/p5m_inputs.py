"""Pre-inference materialization of the small E diagnostic from authenticated retired sources."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path

from scripts import p1_checkpoint, p2_checkpoint, p3_checkpoint
from scripts.p5_blind import PAPER, line, panel, qhash, require, write
from scripts.p5m_evidence import build_input, load_reference

OLD = Path("/home/qiurui96/MedicalHarness/data")
OUT = Path("data/p5m/evidence")
SPECS = (
    (p1_checkpoint, "W16_EXT_05", ("24795142#a2", "37702442#a1")),
    (p2_checkpoint, "W14_EXT_05", ("30145929#a3", "30145929#a11", "37888916#a2",
        "37888916#a13", "39213194#a2", "39213194#a13")),
    (p3_checkpoint, "W12_EXT_12", ("11236773#a2", "11236773#a3", "11236773#a4",
        "11236773#a5", "16192478#a0", "16192478#a2", "22616830#a0",
        "22616830#a1", "22616830#a8")),
)


def material(*, include_catalog=False):
    for i, ((archive, qid, context), expected) in enumerate(zip(SPECS, panel("M"), strict=True), 1):
        ckpt = Path(f"data/p{i}/checkpoint/audit.json")
        manifest = p1_checkpoint.hashes(Path(f"docs/results/p{i}/freeze.sha256"))
        audit = json.loads(p1_checkpoint.checked_bytes(ckpt, manifest[str(ckpt)]))
        hashes = audit["source_sha256"]["traces"]
        root = OLD / qid[:3].lower()
        reference = load_reference(qid, (root / "locked/gold.jsonl").read_bytes())
        docs = [(r["docs"], r["spans"], r["question"])
                for r in archive.traces(root, hashes) if r["qid"] == qid]
        require(len(docs) == 1, "Missing or ambiguous archived input")
        articles, spans, question = docs[0]
        require(qhash(question) == expected, "Wrong question for fixed public position")
        payload, links = build_input(question, reference, articles, context_ids=context,
                                     archived_spans=spans, include_metadata=True)
        require(len(set(context)) == len(context) and not set(context).intersection(
            sid for t in reference["nuggets"] for sid in t["source_span_ids"]), "Nonincremental context")
        if include_catalog:
            keys = ("authors", "doi", "journal", "key", "pmcid", "pmid", "title", "year")
            selected = {d["pmid"] for d in payload["reports"].values()}
            catalog = {k: {f: articles[k].get(f) for f in keys} for k in selected}
            yield qid, payload, links, catalog
        else:
            yield qid, payload, links


def freeze(check):
    digests = []
    rows = list(material())
    require(len(rows) == len(SPECS), "Evidence panel size")
    for name in ("writer", "coordinates"):
        folder = OUT / name
        expected = {f"{j}.json" for j in range(1, len(rows) + 1)} if check else set()
        require(not folder.is_symlink(), "Symlinked evidence directory")
        files = list(folder.iterdir()) if folder.exists() else []
        require({p.name for p in files} == expected and all(
            p.is_file() and not p.is_symlink() for p in files), "Evidence file membership")
    for j, (qid, payload, links) in enumerate(rows, 1):
        for name, obj in (("writer", payload), ("coordinates", links)):
            data = (line(obj) + "\n").encode()
            path = OUT / name / f"{j}.json"
            write(path, data, check)
            digests.append(f"{sha256(data).hexdigest()}  {path}\n")
        print(qid, len(payload["reports"]), "articles,", len(links), "abstract lines")
    write(PAPER / "evidence.sha256", "".join(digests).encode(), check)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    freeze(parser.parse_args().check)
