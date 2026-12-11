"""BM25 retrieval (tantivy): article-level PubMed index and passage-level PMC full-text index.

The indexes also act as the document store (all fields stored), so lookups need nothing else.
"""
import gzip
import json
import re
import time
from pathlib import Path

import tantivy

STOP = set("""a an and are as at be but by can do does for from has have how in into is it its of on or
that the their these this those to was were what when where which who why will with within without
been between both during each than then there they through via whether while not no new since
humans human patients patient study studies""".split())
_WORD = re.compile(r"[A-Za-z0-9]+")


def terms(q):
    """Lowercased content words; lowercase also neutralizes parser operators (AND/OR/NOT)."""
    return [w for w in (t.lower() for t in _WORD.findall(q)) if w not in STOP]


def _doc(**fields):
    return tantivy.Document(**{k: v for k, v in fields.items() if v not in (None, "", [])})


# ---------------------------------------------------------------- PubMed (article level)
def pubmed_schema():
    sb = tantivy.SchemaBuilder()
    for f in ("pmid", "pmcid", "doi", "journal", "authors"):
        sb.add_text_field(f, stored=True, tokenizer_name="raw")
    for f in ("title", "abstract", "mesh"):
        sb.add_text_field(f, stored=True, tokenizer_name="en_stem")
    sb.add_text_field("pub_types", stored=True)
    sb.add_integer_field("year", stored=True, indexed=True, fast=True)
    return sb.build()


def build_pubmed_index(corpus_dir, index_dir, heap_gb=16, threads=32, limit=0):
    index_dir = Path(index_dir)
    index_dir.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(pubmed_schema(), path=str(index_dir))
    w = index.writer(int(heap_gb * 1e9), threads)
    seen, n, t0 = set(), 0, time.time()
    shards = sorted(Path(corpus_dir).glob("*.jsonl.gz"), reverse=True)  # newest shard wins duplicates
    for i, shard in enumerate(shards[: limit or None], 1):
        with gzip.open(shard, "rt", encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                if r["pmid"] in seen:
                    continue
                seen.add(r["pmid"])
                if r.get("deleted") or not (r.get("title") or r.get("abstract")):
                    continue
                w.add_document(_doc(pmid=r["pmid"], pmcid=r.get("pmcid"), doi=r.get("doi"), journal=r.get("journal"),
                                    authors=r.get("authors"), title=r.get("title"), abstract=r.get("abstract"),
                                    mesh=r.get("mesh"), pub_types=r.get("pub_types"), year=r.get("year")))
                n += 1
        if i % 50 == 0:
            print(f"[{i}/{len(shards)}] {n} docs {time.time()-t0:.0f}s", flush=True)
    w.commit()
    w.wait_merging_threads()
    (index_dir / "build.json").write_text(json.dumps(dict(docs=n, shards=len(shards[: limit or None]),
                                                          seconds=round(time.time() - t0))))
    print(f"done: {n} docs in {time.time()-t0:.0f}s", flush=True)


# ---------------------------------------------------------------- PMC (passage level)
def pmc_schema():
    sb = tantivy.SchemaBuilder()
    for f in ("pid", "pmcid", "pmid", "kind"):
        sb.add_text_field(f, stored=True, tokenizer_name="raw")
    sb.add_text_field("section", stored=True, tokenizer_name="en_stem")
    sb.add_text_field("text", stored=True, tokenizer_name="en_stem")
    return sb.build()


def build_pmc_index(corpus_dir, index_dir, allowed=None, heap_gb=16, threads=32):
    index_dir = Path(index_dir)
    index_dir.mkdir(parents=True, exist_ok=True)
    index = tantivy.Index(pmc_schema(), path=str(index_dir))
    w = index.writer(int(heap_gb * 1e9), threads)
    arts = n = 0
    t0 = time.time()
    for part in sorted(Path(corpus_dir).glob("*.jsonl.gz")):
        with gzip.open(part, "rt", encoding="utf-8") as f:
            for line in f:
                a = json.loads(line)
                if a.get("error") or not a.get("pmcid") or (allowed and a["pmcid"] not in allowed):
                    continue
                arts += 1
                for i, p in enumerate(a["passages"]):
                    w.add_document(_doc(pid=f"{a['pmcid']}:{i}", pmcid=a["pmcid"], pmid=a.get("pmid"),
                                        kind=p["kind"], section=p["section"], text=p["text"]))
                    n += 1
    w.commit()
    w.wait_merging_threads()
    (index_dir / "build.json").write_text(json.dumps(dict(articles=arts, passages=n, seconds=round(time.time() - t0))))
    print(f"done: {arts} articles, {n} passages in {time.time()-t0:.0f}s", flush=True)


# ---------------------------------------------------------------- search
class Index:
    def __init__(self, path, fields, boosts=None):
        self.index = tantivy.Index.open(str(path))
        self.schema = self.index.schema
        self.searcher = self.index.searcher()
        self.fields, self.boosts = fields, boosts or {}

    def _hits(self, query, k):
        out = []
        for score, addr in self.searcher.search(query, k).hits:
            d = self.searcher.doc(addr).to_dict()
            d = {key: (v if key in ("authors", "mesh", "pub_types") else v[0]) for key, v in d.items()}
            d["score"] = score
            out.append(d)
        return out

    def text_query(self, q):
        words = terms(q)
        return self.index.parse_query(" ".join(words), self.fields, field_boosts=self.boosts) if words else None

    def search(self, q, k=50, must=()):
        query = self.text_query(q)
        if query is None:
            return []
        if must:
            query = tantivy.Query.boolean_query([(tantivy.Occur.Must, query)] + [(tantivy.Occur.Must, m) for m in must])
        return self._hits(query, k)

    def term(self, field, value):
        return tantivy.Query.term_query(self.schema, field, value)

    def get(self, field, value):
        hits = self._hits(self.term(field, value), 1)
        return hits[0] if hits else None


def pubmed(path):
    return Index(path, ["title", "abstract", "mesh"], {"title": 2.0, "mesh": 1.5})


def pmc(path):
    return Index(path, ["text", "section"], {"section": 0.5})


def year_range(idx, lo=None, hi=None):
    return tantivy.Query.range_query(idx.schema, "year", tantivy.FieldType.Integer, lo or 0, hi or 3000)
