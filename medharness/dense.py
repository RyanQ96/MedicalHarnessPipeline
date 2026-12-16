"""Offline MedCPT retrieval on PubMed shard samples or PMC-linked abstracts.

Run python -m medharness.dense --download-models once to mirror the pinned
encoders. The builder and search API only read local models and corpus files.
"""
import argparse
import gzip
import hashlib
import json
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import RLock

ARTICLE = "data/models/medcpt-article"
QUERY = "data/models/medcpt-query"
INDEX = "data/w2/dense"
WHITELIST = Path("data/raw/Challenge_PMCIDs.txt")
MANIFEST = Path("data/raw/pmc/manifest.jsonl")
PUBMED = Path("data/index/pubmed")
REVISIONS = {
    "Article": (ARTICLE, "d05a736da4bb84ee4057b7f7999485be6ed85465"),
    "Query": (QUERY, "d83a36cc6b8e3a5c5e9d9d6ba156808c1643dcbc"),
}


def _sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download_models():
    """Mirror only tokenizer, config, licensing and safetensors files from upstream."""
    from huggingface_hub import model_info, snapshot_download

    files = ["LICENSE", "README.md", "added_tokens.json", "config.json", "model.safetensors",
             "special_tokens_map.json", "tokenizer.json", "tokenizer_config.json", "vocab.txt"]
    for kind, (folder, rev) in REVISIONS.items():
        repo = f"ncbi/MedCPT-{kind}-Encoder"
        info = model_info(repo, revision=rev, files_metadata=True)
        upstream = {file.rfilename: file for file in info.siblings}
        if info.sha != rev or not set(files).issubset(upstream):
            raise ValueError(f"Unexpected model revision or missing files: {repo}")
        snapshot_download(repo, revision=rev, local_dir=folder, allow_patterns=files, max_workers=4)
        hashes = {}
        for name in files:
            path, source = Path(folder) / name, upstream[name]
            hashes[name] = _sha256(path)
            if source.lfs:
                valid = hashes[name] == source.lfs.sha256
            else:
                blob = f"blob {path.stat().st_size}\0".encode() + path.read_bytes()
                valid = hashlib.sha1(blob).hexdigest() == source.blob_id
            if not valid:
                raise ValueError(f"Upstream checksum mismatch: {repo}/{name}")
        record = dict(repo_id=repo, revision=rev, url=f"https://huggingface.co/{repo}/tree/{rev}",
                      license=info.card_data.license, license_name=info.card_data.license_name,
                      license_file="LICENSE", sha256=hashes)
        (Path(folder) / "provenance.json").write_text(json.dumps(record, indent=2) + "\n")


def _encoder(path, device):
    import torch
    from transformers import AutoModel, AutoTokenizer

    path = Path(path)
    if not path.is_dir():
        raise FileNotFoundError(f"Missing local MedCPT model: {path}")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    model = AutoModel.from_pretrained(path, use_safetensors=True, local_files_only=True, trust_remote_code=False)
    dtype = torch.bfloat16 if str(device).startswith("cuda") else torch.float32
    return tokenizer, model.to(device=device, dtype=dtype).eval()


def _vectors(encoder, texts, max_length):
    import torch

    tokenizer, model = encoder
    with torch.inference_mode():
        batch = tokenizer(texts, padding=True, truncation=True, max_length=max_length,
                          pad_to_multiple_of=8, return_tensors="pt")
        return model(**batch.to(model.device)).last_hidden_state[:, 0, :].contiguous()


def _pair(doc):
    return [doc.get("title") or "", doc.get("abstract") or ""]


class DenseIndex:
    """Exact pilot search or on-demand scoring of a caller's candidate documents.

    The pilot fits in GPU memory as a float matrix. Never use it to infer recall
    on unindexed documents. score() bypasses the pilot and preserves input order.
    """

    def __init__(self, cfg):
        self.path = Path(cfg.get("path", INDEX))
        self.query_model = Path(cfg.get("query_model", QUERY))
        self.article_model = Path(cfg.get("article_model", ARTICLE))
        self.device = cfg.get("device", "cuda:0")
        self.batch_size = cfg.get("batch_size", 128)
        if type(self.batch_size) is not int or self.batch_size < 1:
            raise ValueError("batch_size must be a positive integer")
        self._query = self._article = self._pmids = self._matrix = None
        self._lock = RLock()

    @property
    def pmids(self):
        with self._lock:
            if self._pmids is None:
                meta = json.loads((self.path / "build.json").read_text())
                if meta["dtype"] != "<f2" or meta["metric"] != "inner_product":
                    raise ValueError("Unexpected dense index format")
                for name in ("pmids.txt", "vectors.f16"):
                    if _sha256(self.path / name) != meta["sha256"][name]:
                        raise ValueError(f"Corrupt dense index file: {name}")
                ids = (self.path / "pmids.txt").read_text().splitlines()
                if len(ids) != meta["counts"]["indexed"] or len(ids) != len(set(ids)):
                    raise ValueError("Unexpected number of unique PMIDs")
                if (self.path / "vectors.f16").stat().st_size != 2 * len(ids) * meta["dimension"]:
                    raise ValueError("Dense index shape mismatch")
                self._meta, self._pmids = meta, ids
            return self._pmids

    def _query_vector(self, question):
        if self._query is None:
            self._query = _encoder(self.query_model, self.device)
        return _vectors(self._query, [question], 64)[0].float()

    def search(self, question, k):
        """Return up to k PMIDs by unnormalized inner product. Ties keep index order."""
        if k <= 0:
            return []
        with self._lock:
            ids = self.pmids
            if self._matrix is None:
                for name, sha in self._meta["models"]["query"]["sha256"].items():
                    if _sha256(self.query_model / name) != sha:
                        raise ValueError(f"Query encoder differs from the pilot: {name}")
                import numpy as np
                import torch

                vectors = np.fromfile(self.path / "vectors.f16", dtype="<f2").reshape(len(ids), -1)
                self._matrix = torch.from_numpy(vectors).to(self.device, dtype=torch.float32)
            scores = self._matrix @ self._query_vector(question)
            order = scores.argsort(descending=True, stable=True)[:k].tolist()
            return [ids[i] for i in order]

    def score(self, question, docs):
        """Score unfiltered title/abstract pairs, including articles outside the sampled shards."""
        if not docs:
            return []
        with self._lock:
            if self._article is None:
                self._article = _encoder(self.article_model, self.device)
            query = self._query_vector(question)
            scores = []
            for start in range(0, len(docs), self.batch_size):
                pairs = [_pair(doc) for doc in docs[start:start + self.batch_size]]
                vectors = _vectors(self._article, pairs, 512).half().float()
                scores.extend((vectors @ query).tolist())
            return scores


def _sample(corpus, stride):
    """Pick middle shards in each block, including a final block if it reaches the midpoint."""
    if stride < 1:
        raise ValueError("stride must be positive")
    files = sorted(Path(corpus).glob("pubmed*.jsonl.gz"))
    return files[(stride - 1) // 2::stride][::-1]


def _records(shard, seen, counts):
    with gzip.open(shard, "rb") as stream:
        for line in stream:
            doc = json.loads(line)
            counts["rows"] += 1
            pmid = doc["pmid"]
            if pmid in seen:
                counts["duplicate"] += 1
                continue
            seen.add(pmid)
            if doc.get("deleted"):
                counts["deleted"] += 1
            elif "Retracted Publication" in doc.get("pub_types", []):
                counts["retracted"] += 1
            elif not (doc.get("abstract") or "").strip():
                counts["no_abstract"] += 1
            else:
                yield pmid, _pair(doc)


def _pmc_ids(manifest, allowed, counts):
    """Take the PMC download inventory's PMID crosswalk, without reading article content."""
    ids = {}
    for row in manifest:
        counts["rows"] += 1
        if row["pmcid"] not in allowed:
            counts["not_whitelisted"] += 1
        elif row.get("status") != "ok":
            counts["unavailable"] += 1
        elif row.get("is_retracted") is not False:
            counts["pmc_retracted_or_unknown"] += 1
        elif not row.get("pmid"):
            counts["no_pmid"] += 1
        else:
            pmid = str(row["pmid"])
            if pmid in ids:
                counts["duplicate"] += 1
            ids.setdefault(pmid, set()).add(row["pmcid"])
    return ids


def _pmc_groups(counts):
    """Bulk lookups keep corpus access bounded. Sort by PMID for stable group order."""
    import tantivy
    from . import index

    allowed = set(WHITELIST.read_text().split())
    with MANIFEST.open() as stream:
        by_id = _pmc_ids(map(json.loads, stream), allowed, counts)
    keys = sorted(by_id)
    print(f"{len(keys)} eligible PMC-linked PMIDs before PubMed join", flush=True)
    idx = index.pubmed(PUBMED)

    def lookup(chunk):
        query = tantivy.Query.term_set_query(idx.schema, "pmid", chunk)
        hits = idx._hits(query, len(chunk))
        stats = Counter(no_pubmed=len(chunk) - len(hits))
        result = []
        for doc in hits:
            if doc.get("pmcid") and doc["pmcid"] not in by_id[doc["pmid"]]:
                stats["pmcid_mismatch"] += 1
            elif "Retracted Publication" in doc.get("pub_types", []):
                stats["retracted"] += 1
            elif not (doc.get("abstract") or "").strip():
                stats["no_abstract"] += 1
            else:
                result.append((doc["pmid"], _pair(doc)))
        return sorted(result), stats

    # Prefetch exactly one group while the GPU processes the current one.
    chunks = (keys[i:i + 20000] for i in range(0, len(keys), 20000))
    with ThreadPoolExecutor(1) as worker:
        pending = worker.submit(lookup, next(chunks)) if keys else None
        i = 0
        while pending is not None:
            rows, stats = pending.result()
            counts.update(stats)
            chunk = next(chunks, None)
            pending = worker.submit(lookup, chunk) if chunk else None
            i += 1
            yield f"PMC group {i}", rows


def build(corpus, out, stride=100, batch_size=128, device="cuda:0", pmc=False):
    """Stream length-bucketed batches to a flat FP16 matrix, paired with a PMID file."""
    start = time.perf_counter()
    import torch
    import transformers

    shards = [] if pmc else _sample(corpus, stride)
    if (not pmc and not shards) or batch_size < 1:
        raise ValueError("No pilot shards or invalid batch size")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    models = {}
    for name, folder in (("article", ARTICLE), ("query", QUERY)):
        provenance = json.loads((Path(folder) / "provenance.json").read_text())
        for file, sha in provenance["sha256"].items():
            if _sha256(Path(folder) / file) != sha:
                raise ValueError(f"Changed encoder file: {folder}/{file}")
        models[name] = provenance
    encoder = _encoder(ARTICLE, device)
    dimension = encoder[1].config.hidden_size
    counts, seen = Counter(), set()
    groups = _pmc_groups(counts) if pmc else ((s.name, _records(s, seen, counts)) for s in shards)
    ready = time.perf_counter()
    with (out / "pmids.txt").open("w") as ids, (out / "vectors.f16").open("wb") as matrix:
        for name, records in groups:
            rows = sorted(records, key=lambda r: len(r[1][0]) + len(r[1][1]))
            for i in range(0, len(rows), batch_size):
                pmids, pairs = zip(*rows[i:i + batch_size])
                vec = _vectors(encoder, list(pairs), 512).half().cpu()
                if not torch.isfinite(vec).all():
                    raise ValueError("Invalid article vector")
                matrix.write(vec.numpy().astype("<f2", copy=False).tobytes())
                ids.writelines(f"{p}\n" for p in pmids)
                counts["indexed"] += len(pmids)
            elapsed = time.perf_counter() - ready
            print(f"{name}: {len(rows)}, total {counts['indexed']} in {elapsed:.1f}s, "
                  f"{counts['indexed']/elapsed:.1f} abstracts/s", flush=True)
    if not counts["indexed"]:
        raise ValueError("No eligible abstracts")
    elapsed = time.perf_counter() - ready
    files = {name: _sha256(out / name) for name in ("pmids.txt", "vectors.f16")}
    meta = dict(counts=dict(counts), dimension=dimension, dtype="<f2", metric="inner_product",
                article_max_length=512, query_max_length=64, batch_size=batch_size, stride=stride,
                shards=[s.name for s in shards], models=models, sha256=files, torch=torch.__version__,
                transformers=transformers.__version__, model_dtype=str(encoder[1].dtype),
                device=torch.cuda.get_device_name(device) if device.startswith("cuda") else device,
                indexing_seconds=elapsed, abstracts_per_second=counts["indexed"] / elapsed,
                total_seconds=time.perf_counter() - start)
    if pmc:
        meta.update(stride=None, collection="whitelisted_pmc_pubmed_abstracts",
                    sources={str(f): _sha256(f) for f in (MANIFEST, WHITELIST, PUBMED / "build.json")})
    (out / "build.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(counts, flush=True)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download-models", action="store_true", help="mirror pinned encoders and exit")
    parser.add_argument("--corpus", default="data/corpus/pubmed")
    parser.add_argument("--pmc", action="store_true", help="use whitelisted PMC-linked PubMed abstracts")
    parser.add_argument("--out", help="new directory (default data/w2/dense or data/w2/dense-pmc)")
    parser.add_argument("--stride", type=int, default=100)
    parser.add_argument("--batch-size", type=int, default=128)
    parser.add_argument("--device", default="cuda:0")
    args = vars(parser.parse_args())
    if args.pop("download_models"):
        download_models()
    else:
        if not args["out"]:
            args["out"] = INDEX + ("-pmc" if args["pmc"] else "")
        build(**args)
