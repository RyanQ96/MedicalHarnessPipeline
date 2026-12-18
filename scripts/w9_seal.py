"""Verify both W9 author batches against local PubMed and freeze a question-only input and private gold."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from medharness import index
from medharness.corpus import sentences


ROOT = Path(__file__).resolve().parents[1]
QIDS = {f"W9_EXT_{i:02d}" for i in range(1, 13)}
STRATA = {"clinical": {"clinical_named": 3, "clinical_open": 3}, "basic": {"basic_open": 6}}


class InvalidBatch(ValueError):
    """Only fixed labels, row numbers and validated QIDs may appear in this error."""


def require(ok, where, field):
    if not ok:
        raise InvalidBatch(f"{where} {field}")


def unique_keys(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError
    return obj


def rows(raw, label):
    result = []
    for i, line in enumerate(raw.splitlines(), 1):
        try:
            row = json.loads(line.decode("utf-8"), object_pairs_hook=unique_keys)
            # Also reject non-finite numbers and unpaired Unicode surrogates.
            json.dumps(row, allow_nan=False, ensure_ascii=False).encode()
        except (ValueError, RecursionError):
            raise InvalidBatch(f"{label} row {i} JSON") from None
        require(isinstance(row, dict), f"{label} row {i}", "object")
        result.append(row)
    require(result, label, "rows")
    return result


def normalized(s):
    return " ".join(s.casefold().split())


def nonempty(s):
    return isinstance(s, str) and s.strip()


def identities(g):
    """Collect old and new formats, including single-paper gold and atomic demo units."""
    yield "qid", g["qid"]
    for field in ("question", "topic_family", "topic_id"):
        if field in g:
            yield "question" if field == "question" else "topic_family", normalized(g[field])
    for pmid in [*g.get("pmids", []), *g.get("out_of_corpus_pmids", [])]:
        yield "pmids", str(pmid)
    for row in [g, *g.get("sources", []), *g["nuggets"]]:
        if "source_pmid" in row:
            yield "pmids", str(row["source_pmid"])
    for n in g["nuggets"]:
        if "text" in n:
            yield "nuggets.text", normalized(n["text"])
        for unit in n.get("units", []):
            yield "nuggets.text", normalized(unit)


def check_quote(qid, row, text_key, ids_key, doc):
    text, ids = row.get(text_key), row.get(ids_key)
    require(isinstance(ids, list) and ids and all(map(nonempty, ids)), qid, ids_key)
    pmid, abstract = doc["pmid"], doc["abstract"]
    first = re.fullmatch(r"[0-9]+#a([0-9]+)", ids[0])
    parts = sentences(abstract)
    require(first and len(first[1]) <= len(str(len(parts))), qid, ids_key)
    start = int(first[1])
    end = start + len(ids)
    require(end <= len(parts) and ids == [f"{pmid}#a{i}" for i in range(start, end)], qid, ids_key)
    require(nonempty(text) and text in abstract and sentences(text) == parts[start:end], qid, text_key)


def check_gold(g, pubmed, *, papers=2):
    qid = g["qid"]
    require(nonempty(g.get("topic_family")), qid, "topic_family")
    require(g.get("out_of_corpus_pmids", []) == [], qid, "out_of_corpus_pmids")
    sources, nuggets = g.get("sources"), g.get("nuggets")
    require(isinstance(sources, list) and len(sources) == papers and all(isinstance(s, dict) for s in sources),
            qid, "sources")
    pmids = [s.get("source_pmid") for s in sources]
    require(all(nonempty(p) and re.fullmatch("[1-9][0-9]*", p) for p in pmids)
            and len(set(pmids)) == papers and g.get("pmids") == pmids, qid, "pmids")
    docs = {}
    question = normalized(g["question"])
    for src, pmid in zip(sources, pmids):
        doc = pubmed.get("pmid", pmid)
        require(doc and doc.get("pmid") == pmid and nonempty(doc.get("abstract")), qid, "source_pmid")
        require(not {"Review", "Systematic Review", "Meta-Analysis", "Retracted Publication",
                     "Retraction of Publication", "Published Erratum"}.intersection(doc.get("pub_types", [])),
                qid, "pub_types")
        docs[pmid] = doc
        require(src.get("abstract_sha256") == sha256(doc["abstract"].encode()).hexdigest(), qid, "abstract_sha256")
        for key, expected in (("source_title", doc.get("title")), ("source_year", doc.get("year")),
                              ("first_author", (doc.get("authors") or [None])[0])):
            if key in src:
                require(src[key] == expected, qid, key)
        check_quote(qid, src, "source_scope", "scope_ids", doc)
        if "study_identifier_span" in src or "study_identifier_ids" in src:
            check_quote(qid, src, "study_identifier_span", "study_identifier_ids", doc)
        require(pmid not in question and all(normalized(t) not in question for t in
                (doc.get("title"), src["source_scope"], src.get("study_identifier_span")) if t), qid, "info_need")

    require(isinstance(nuggets, list) and len(nuggets) == 4 and all(isinstance(n, dict) for n in nuggets),
            qid, "nuggets")
    require([n.get("id") for n in nuggets] == ["n1", "n2", "n3", "n4"], qid, "nuggets.id")
    counts = Counter()
    targets = set()
    for n in nuggets:
        pmid = n.get("source_pmid")
        require(pmid in pmids, qid, "nuggets.source_pmid")
        counts[pmid] += 1
        check_quote(qid, n, "source_span", "source_span_ids", docs[pmid])
        require(nonempty(n.get("text")) and normalized(n["text"]) not in targets, qid, "nuggets.text")
        targets.add(normalized(n["text"]))
        elements = n.get("key_elements")
        require(isinstance(elements, list) and elements and all(map(nonempty, elements)), qid, "key_elements")
        require(normalized(n["text"]) not in question and normalized(n["source_span"]) not in question,
                qid, "info_need")
    require(sorted(counts.values()) == ([2, 2] if papers == 2 else [1, 1, 2]), qid, "nuggets.source_pmid")


def seal(source, out, pubmed, prior, *, qids=QIDS, strata=STRATA, three=frozenset()):
    require(not out.exists() and not out.is_symlink(), "out", "already exists")
    require(source.resolve() not in out.resolve().parents, "out", "inside source")
    earlier = sorted(prior.glob("*gold*.jsonl"))
    require(earlier, "eval", "gold")
    seen = {item for path in earlier for g in rows(path.read_bytes(), "eval") for item in identities(g)}
    inputs, questions, gold = {}, {}, {}
    for group, expected in strata.items():
        batches = {}
        for kind, key in (("questions", "info_need_id"), ("gold", "qid")):
            name = f"{group}_{kind}.jsonl"
            raw = (source / name).read_bytes()
            inputs[name] = sha256(raw).hexdigest()
            batch = batches[kind] = {}
            for i, row in enumerate(rows(raw, name), 1):
                qid = row.get(key)
                require(isinstance(qid, str) and qid in qids and qid not in batch and qid not in gold,
                        f"{name} row {i}", key)
                batch[qid] = row
            require(len(batch) == sum(expected.values()), name, "rows")
        require(batches["questions"].keys() == batches["gold"].keys(), group, "qid")
        for qid, g in batches["gold"].items():
            q = batches["questions"][qid]
            require(set(q) == {"info_need_id", "info_need"}, qid, "question fields")
            require(nonempty(q["info_need"]) and q["info_need"] == g.get("question"), qid, "info_need")
            require(g.get("stratum") in list(expected), qid, "stratum")
            check_gold(g, pubmed, papers=3 if qid in three else 2)
            items = set(identities(g))
            for field, value in sorted(items):
                require((field, value) not in seen, qid, f"duplicate {field}")
            seen.update(items)
        require(Counter(g["stratum"] for g in batches["gold"].values()) == expected, group, "stratum")
        questions.update(batches["questions"])
        gold.update(batches["gold"])

    require(gold.keys() == qids, "cohort", "ids")
    files = {}
    for name, records in (("questions.jsonl", questions), ("gold.jsonl", gold)):
        files[name] = "".join(json.dumps(records[qid], sort_keys=True, ensure_ascii=False) + "\n"
                              for qid in sorted(qids)).encode()
    manifest = dict(n=len(gold), strata=Counter(g["stratum"] for g in gold.values()),
                    pmids=len({p for g in gold.values() for p in g["pmids"]}),
                    nuggets=sum(len(g["nuggets"]) for g in gold.values()),
                    source_sha256=inputs, sha256={k: sha256(v).hexdigest() for k, v in files.items()})
    files["manifest.json"] = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        for name, raw in files.items():
            path = Path(tmp) / name
            path.write_bytes(raw)
            path.chmod(0o400)
        require(not out.exists() and not out.is_symlink(), "out", "already exists")
        Path(tmp).rename(out)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--prefix", default="W9_EXT")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"[A-Za-z0-9_]+", args.prefix):
        parser.error("Invalid question prefix")
    try:
        manifest = seal(args.source, args.out, index.pubmed(ROOT / "data/index/pubmed"), ROOT / "eval",
                        qids={f"{args.prefix}_{i:02d}" for i in range(1, 13)})
    except InvalidBatch as e:
        parser.error(str(e))
    except Exception:
        # Parser, filesystem and index exceptions can contain private input or paper identifiers.
        parser.error("Unable to verify inputs, local index or output")
    print(json.dumps(manifest, sort_keys=True))


if __name__ == "__main__":
    main()
