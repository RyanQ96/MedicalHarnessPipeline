"""Source layer: PubMed citation XML and PMC JATS XML -> normalized JSONL.gz records.

Raw files stay immutable; these records are the retrieval view. Text is whitespace-normalized
so that every excerpt we submit is a verbatim substring of a record field.
"""
import gzip
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

WS = re.compile(r"\s+")
SKIP_IN_PARA = {"table-wrap", "fig", "disp-formula", "fn", "table-wrap-foot"}


def norm(s):
    return WS.sub(" ", s or "").strip()


def text(el, skip=frozenset()):
    """Whitespace-normalized text of a subtree, optionally skipping some child tags."""
    if el is None:
        return ""
    if not skip:
        return norm("".join(el.itertext()))

    def walk(e):
        parts = [e.text or ""]
        for ch in e:
            if ch.tag not in skip and not str(ch.tag).endswith("}math"):
                parts.append(walk(ch))
            parts.append(ch.tail or "")
        return "".join(parts)

    return norm(walk(el))


# ---------------------------------------------------------------- sentences
_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[\"'])")
_ABBR = ("et al.", "e.g.", "i.e.", "vs.", "Fig.", "Figs.", "approx.", "ca.", "Dr.", "No.", "Ref.", "Refs.",
         "cf.", "Eq.", "St.", "Inc.", "Ltd.", "Co.", "U.S.", "spp.", "sp.", "resp.", "Suppl.", "Vol.")


def sentences(s):
    """Rule-based sentence split; returns verbatim substrings of `s` (blocks split on newlines)."""
    out = []
    for block in s.split("\n"):
        start = 0
        for m in _BOUNDARY.finditer(block):
            seg = block[start:m.start()]
            if seg.endswith(_ABBR) or re.search(r"(?:^|\s)[A-Z]\.$", seg):
                continue
            if seg.strip():
                out.append(seg.strip())
            start = m.end()
        if block[start:].strip():
            out.append(block[start:].strip())
    return out


# ---------------------------------------------------------------- PubMed
def _year(pubdate):
    if pubdate is None:
        return None
    y = pubdate.findtext("Year")
    if not y:
        m = re.search(r"\d{4}", pubdate.findtext("MedlineDate") or "")
        y = m.group() if m else None
    return int(y) if y else None


def parse_pubmed_article(el):
    mc = el.find("MedlineCitation")
    art = mc.find("Article")
    ids = {a.get("IdType"): norm(a.text) for a in el.findall("PubmedData/ArticleIdList/ArticleId")}
    abstract = []
    for at in art.findall("Abstract/AbstractText"):
        t, label = text(at), at.get("Label")
        if t:
            abstract.append(f"{label}: {t}" if label and label.upper() not in ("UNLABELLED", "UNASSIGNED") else t)
    authors = []
    for a in art.findall("AuthorList/Author"):
        name = norm(f"{a.findtext('LastName') or ''} {a.findtext('Initials') or ''}") or norm(a.findtext("CollectiveName"))
        if name:
            authors.append(name)
    return dict(
        pmid=norm(mc.findtext("PMID")),
        pmcid=ids.get("pmc") or None,
        doi=ids.get("doi") or None,
        title=text(art.find("ArticleTitle")) or text(art.find("VernacularTitle")),
        abstract="\n".join(abstract),
        journal=norm(art.findtext("Journal/Title") or art.findtext("Journal/ISOAbbreviation")),
        year=_year(art.find("Journal/JournalIssue/PubDate")) or _year(art.find("ArticleDate")),
        authors=authors,
        pub_types=[text(p) for p in art.findall("PublicationTypeList/PublicationType")],
        mesh=[text(m.find("DescriptorName")) for m in mc.findall("MeshHeadingList/MeshHeading")],
        keywords=[text(k) for k in mc.findall("KeywordList/Keyword")],
        lang=norm(art.findtext("Language")),
    )


def iter_pubmed(path):
    with gzip.open(path, "rb") as f:
        for _, el in ET.iterparse(f, events=("end",)):
            if el.tag == "PubmedArticle":
                yield parse_pubmed_article(el)
                el.clear()
            elif el.tag == "DeleteCitation":
                for p in el.findall("PMID"):
                    yield dict(pmid=norm(p.text), deleted=True)
                el.clear()


# ---------------------------------------------------------------- PMC JATS
def _caption(el):
    return norm(f"{text(el.find('label'))} {text(el.find('caption'))}")


def _table(el, max_chars=4000):
    rows = ["; ".join(text(c) for c in tr if c.tag in ("td", "th")) for tr in el.iter("tr")]
    foot = text(el.find("table-wrap-foot"))
    return norm(f"{_caption(el)} {' | '.join(r for r in rows if r)} {foot}")[:max_chars]


def parse_pmc(path):
    root = ET.parse(path).getroot()
    meta = root.find("front/article-meta")
    ids = {a.get("pub-id-type"): norm(a.text) for a in meta.findall("article-id")}
    passages = []

    def add(kind, section, t):
        if t:
            passages.append(dict(kind=kind, section=section, text=t))

    for ab in meta.findall("abstract"):
        for p in ab.iter("p"):
            add("abstract", "Abstract", text(p, SKIP_IN_PARA))

    def walk(node, path):
        section = " > ".join(p for p in path if p)
        for ch in node:
            tag = ch.tag
            if tag == "sec":
                walk(ch, path + [text(ch.find("title"))])
            elif tag == "p":
                add("p", section, text(ch, SKIP_IN_PARA))
                for sub in ch.iter():
                    if sub.tag == "fig":
                        add("fig", section, _caption(sub))
                    elif sub.tag == "table-wrap":
                        add("table", section, _table(sub))
            elif tag == "fig":
                add("fig", section, _caption(ch))
            elif tag == "table-wrap":
                add("table", section, _table(ch))
            elif tag in ("list", "boxed-text", "disp-quote", "fig-group", "table-wrap-group", "list-item"):
                walk(ch, path)

    body = root.find("body")
    if body is not None:
        walk(body, [])
    return dict(
        pmcid=ids.get("pmcid") or (f"PMC{ids['pmc']}" if ids.get("pmc") else None),
        pmid=ids.get("pmid") or None,
        doi=ids.get("doi") or None,
        title=text(meta.find("title-group/article-title")),
        article_type=root.get("article-type"),
        passages=passages,
    )


# ---------------------------------------------------------------- batch jobs
def _write(out, records):
    tmp = out.with_suffix(".tmp")
    n = 0
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
            n += 1
    tmp.replace(out)
    return n


def _pubmed_job(args):
    src, out = args
    return src.name, _write(out, iter_pubmed(src))


def _pmc_job(args):
    files, out = args
    def gen():
        for p in files:
            try:
                yield dict(parse_pmc(p), source=p.name)
            except ET.ParseError as e:
                yield dict(source=p.name, error=f"parse: {e}")
    return out.name, _write(out, gen())


def build_pubmed(raw_dir, out_dir, workers=64):
    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(p, out_dir / p.name.replace(".xml.gz", ".jsonl.gz")) for p in sorted(raw_dir.glob("*.xml.gz"))]
    jobs = [j for j in jobs if not j[1].exists()]
    with ProcessPoolExecutor(workers) as ex:
        for i, (name, n) in enumerate(ex.map(_pubmed_job, jobs), 1):
            print(f"[{i}/{len(jobs)}] {name}: {n} records", flush=True)


def build_pmc(raw_dir, out_dir, workers=64):
    raw_dir, out_dir = Path(raw_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(sorted(d.glob("*.xml")), out_dir / f"part-{d.name}.jsonl.gz") for d in sorted((raw_dir / "xml").iterdir())]
    jobs = [j for j in jobs if j[0] and not j[1].exists()]
    with ProcessPoolExecutor(workers) as ex:
        for i, (name, n) in enumerate(ex.map(_pmc_job, jobs), 1):
            print(f"[{i}/{len(jobs)}] {name}: {n} articles", flush=True)
