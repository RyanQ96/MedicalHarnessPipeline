"""Retrieval: BM25 (tantivy) over PubMed title/abstract and PMC full-text passages, RRF fusion,
MedCPT cross-encoder reranking, and per-paper reading packets of numbered verbatim sentences.
"""
import concurrent.futures as cf
import re
import threading
from collections import defaultdict

from medharness import index as mhindex

from .text import abstract_units, passage_units

RETRACTED = {"Retracted Publication", "Retraction of Publication"}


class Retriever:
    def __init__(self, pubmed_dir="data/index/pubmed", pmc_dir="data/index/pmc", workers=24):
        self.pubmed = mhindex.pubmed(pubmed_dir)
        self.pmc = mhindex.pmc(pmc_dir) if pmc_dir else None
        self.pool = cf.ThreadPoolExecutor(workers)

    # ------------------------------------------------------------ raw searches
    def pubmed_search(self, q, k=50, year_lo=None, year_hi=None):
        must = [mhindex.year_range(self.pubmed, year_lo, year_hi)] if (year_lo or year_hi) else ()
        hits = self.pubmed.search(q, k, must=must)
        return [h for h in hits if not (set(h.get("pub_types") or []) & RETRACTED)]

    def phrase_search(self, phrase, k=10, year_lo=None, year_hi=None):
        """Exact phrase over PubMed title+abstract (tokens in order, stemmed like the index). Used for
        registry lines such as 'EARLY-AF ClinicalTrials.gov number', where the acronym alone is common words."""
        words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", phrase)]
        if len(words) < 2:
            return []
        try:
            query = self.pubmed.index.parse_query('"' + " ".join(words) + '"', ["title", "abstract"])
        except ValueError:
            return []
        if year_lo or year_hi:
            query = mhindex.tantivy.Query.boolean_query([(mhindex.tantivy.Occur.Must, query),
                                                         (mhindex.tantivy.Occur.Must, mhindex.year_range(self.pubmed, year_lo, year_hi))])
        hits = self.pubmed._hits(query, k)
        return [h for h in hits if not (set(h.get("pub_types") or []) & RETRACTED)]

    def pmc_search(self, q, k=50):
        return self.pmc.search(q, k) if self.pmc else []

    def pmc_article_passages(self, pmcid, q, k=8):
        if not self.pmc:
            return []
        return self.pmc.search(q, k, must=[self.pmc.term("pmcid", pmcid)])

    def has_fulltext(self, pmcid):
        return bool(self.pmc and pmcid and self.pmc.get("pmcid", pmcid))

    def get_pubmed(self, pmid):
        return self.pubmed.get("pmid", str(pmid))

    def has_fulltext(self, pmcid):
        """True when the article's full text is in the PMC whitelist index (cached)."""
        if not pmcid or not self.pmc:
            return False
        cache = self.__dict__.setdefault("_ft_cache", {})
        if pmcid not in cache:
            cache[pmcid] = self.pmc.get("pmcid", pmcid) is not None
        return cache[pmcid]

    def get_pubmed_by_pmcid(self, pmcid):
        return self.pubmed.get("pmcid", pmcid)

    # ------------------------------------------------------------ fused multi-query retrieval
    def multi_search(self, queries, k_pubmed=80, k_pmc=100, year_lo=None, year_hi=None, rrf_k=60):
        """RRF over (query x index) rankings at article level. Returns [(key, fused_score, doc)]."""
        jobs = []
        for q in queries:
            jobs.append(("pubmed", q, self.pool.submit(self.pubmed_search, q, k_pubmed, year_lo, year_hi)))
            if self.pmc:
                jobs.append(("pmc", q, self.pool.submit(self.pmc_search, q, k_pmc)))
        fused, docs, pmc_only, best = defaultdict(float), {}, {}, {}
        for kind, q, fut in jobs:
            seen = set()
            rank = 0
            for h in fut.result():
                if kind == "pubmed":
                    key = h["pmid"]
                    docs.setdefault(key, h)
                else:
                    key = h.get("pmid") or h["pmcid"]
                    if key not in docs:
                        pmc_only.setdefault(key, h)
                if key in seen:
                    continue
                seen.add(key)
                rank += 1
                fused[key] += 1.0 / (rrf_k + rank)
                best[key] = min(best.get(key, rank), rank)  # best rank in any single (query x index) ranking
        out = []
        for key, score in sorted(fused.items(), key=lambda x: -x[1]):
            doc = docs.get(key)
            if doc is None:
                p = pmc_only[key]
                doc = (self.get_pubmed(p["pmid"]) if p.get("pmid") else None) or self.get_pubmed_by_pmcid(p["pmcid"])
                if doc is None:
                    doc = dict(pmid=p.get("pmid"), pmcid=p["pmcid"], title="", abstract="", year=None, journal="",
                               authors=[], pub_types=[], mesh=[])
                if set(doc.get("pub_types") or []) & RETRACTED:
                    continue
                if year_lo or year_hi:
                    y = doc.get("year")
                    if y and ((year_lo and y < year_lo) or (year_hi and y > year_hi)):
                        continue
            doc["_best_rank"] = best[key]
            out.append((key, score, doc))
        return out

    # ------------------------------------------------------------ reading packets
    def packet(self, doc, focus_query, n_passages=6, max_units=60):
        """Numbered verbatim sentences for one paper: abstract + best-matching full-text passages."""
        units = []
        for label, s in abstract_units(doc.get("abstract") or ""):
            units.append(dict(text=s, section=f"Abstract{(' > ' + label) if label else ''}", src="abstract"))
        pmcid = doc.get("pmcid")
        fulltext = False
        if pmcid and self.pmc and focus_query:
            seen = set()
            for p in self.pmc_article_passages(pmcid, focus_query, k=n_passages + 4):
                if p.get("kind") not in ("p", "fig") or p["text"] in seen:
                    continue
                seen.add(p["text"])
                fulltext = True
                for s in passage_units(p["text"]):
                    units.append(dict(text=s, section=p.get("section") or "Body", src="pmc", pid=p["pid"]))
                if len(seen) >= n_passages:
                    break
        if not units and pmcid and self.pmc:  # PMC-only record without a PubMed abstract
            for p in self.pmc_article_passages(pmcid, "abstract background methods results conclusion", k=6):
                for s in passage_units(p["text"]):
                    units.append(dict(text=s, section=p.get("section") or "Abstract", src="pmc", pid=p["pid"]))
        dedup, seen = [], set()
        for u in units:
            if u["text"] in seen:
                continue
            seen.add(u["text"])
            dedup.append(u)
        units = dedup[:max_units]
        for i, u in enumerate(units, 1):
            u["id"] = f"S{i}"
        return dict(key=doc.get("pmid") or pmcid, pmid=doc.get("pmid"), pmcid=pmcid, title=doc.get("title") or "",
                    year=doc.get("year"), journal=doc.get("journal") or "", authors=doc.get("authors") or [],
                    pub_types=doc.get("pub_types") or [], fulltext=fulltext, units=units)


class Reranker:
    """MedCPT cross-encoder (query, title+abstract) relevance scores."""

    def __init__(self, path="data/models/medcpt", device="cuda", batch=64, max_len=512):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path)
        self.model = AutoModelForSequenceClassification.from_pretrained(path).to(device).eval()
        if device.startswith("cuda"):
            self.model = self.model.half()
        self.device, self.batch, self.max_len = device, batch, max_len
        self.lock = threading.Lock()

    def score(self, query, texts):
        out = []
        with self.lock, self.torch.inference_mode():
            for i in range(0, len(texts), self.batch):
                chunk = texts[i:i + self.batch]
                enc = self.tok([[query, t] for t in chunk], truncation=True, padding=True, max_length=self.max_len,
                               return_tensors="pt").to(self.device)
                out.extend(self.model(**enc).logits[:, 0].float().cpu().tolist())
        return out
