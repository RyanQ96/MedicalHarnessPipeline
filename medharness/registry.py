"""Use co-occurring trial acronyms and registrations as local PubMed search leads only."""
import re
import time
from collections import defaultdict

_CODE = re.compile(r"\b(?:NCT|ISRCTN)\d{8}\b", re.I)
_NAME = re.compile(r"\b[A-Z][A-Z0-9]{1,}(?:-[A-Z0-9]{2,})+\b")
_SECONDARY = re.compile(r"\b(?:baseline|protocol|rationale|design|post.hoc|subgroup|secondary analysis|"
                        r"subanalysis|substudy|prespecified analysis|cost.effectiveness)\b", re.I)


def leads(question, docs, minimum=2):
    """Require independent documents, a single named target and one unambiguous registration."""
    if not re.search(r"\b(?:trials?|randomi[sz]ed|RCTs?)\b", question, re.I):
        return []
    names = list(dict.fromkeys(_NAME.findall(question)))
    if not names:
        return []
    votes = defaultdict(lambda: defaultdict(set))
    for d in docs:
        if not d.get("pmid"):
            continue
        codes = set(_CODE.findall(d["abstract"].upper()))
        if len(codes) != 1:
            continue
        text = (d["title"] + " " + d["abstract"]).upper()
        matched = [n for n in names if re.search(r"\b" + re.escape(n) + r"\b", text)]
        if len(matched) == 1:
            votes[matched[0]][codes.pop()].add(d["pmid"])
    result = []
    for name in names:
        supported = [(k, v) for k, v in votes[name].items() if len(v) >= minimum]
        if len(supported) == 1:
            code, sources = supported[0]
            result.append(dict(name=name, code=code, sources=sorted(sources)))
    return result


def retrieve(h, s, cfg):
    """Read one early eligible randomized report per lead before later secondary reports."""
    start = time.time()
    hints = leads(s.question, s.docs.values(), cfg.get("min_reports", 2))[:cfg.get("limit", 4)]
    if not hints:
        return
    before, rid = len(s.docs), len(s.rounds)
    chosen = []
    for hint in hints:
        reports = []
        for hit in h.pubmed.search(hint["code"], cfg.get("depth", 64)):
            d = h._doc(hit)
            abstract = d["abstract"]
            if ("Randomized Controlled Trial" not in d["pub_types"] or _SECONDARY.search(d["title"])
                    or hint["code"] not in {k.upper() for k in _CODE.findall(abstract)}
                    or not re.search(r"\b(?:results|hazard ratio|risk ratio|relative risk)\b", abstract, re.I)
                    or not h._eligible(d, s.plan.get("min_year"))):
                continue
            reports.append(d)
        if reports:
            report = min(reports, key=lambda d: (d["year"] or 9999, len(d["title"]), d["key"]))
            h._admit(s, report, s.plan.get("min_year"))
            hint["candidate"] = report["key"]
            if report["key"] not in chosen:
                chosen.append(report["key"])
    if not chosen:
        s.log("registry_search", start, leads=hints, hits=[])
        return
    top = []
    for i, key in enumerate(chosen):
        score = 1 / (60 + i + 1)
        s.docs[key]["rounds"][str(rid)] = score
        s.docs[key]["rrf"] += score
        top.append((key, score))
    queries = [hint["code"] for hint in hints]
    s.rounds.append(dict(tag="SEARCH_REGISTRY", queries=queries))
    s.log("retrieve", start, tag="SEARCH_REGISTRY", round=rid, queries=queries, leads=hints, top=top,
          total_docs=len(s.docs), new_docs=len(s.docs) - before)


def bundles(h, s):
    """Reserve a methods and outcomes block only when the abstract corroborates the trial name."""
    found = {}
    for event in s.events:
        if event.get("tag") != "SEARCH_REGISTRY" or event["stage"] != "retrieve":
            continue
        for lead in event["leads"]:
            if not lead.get("candidate"):
                continue
            key = lead["candidate"]
            abstract = [sp for sp in h.spans_of(s.docs[key]) if sp["view"] == "abstract"]
            label = [sp for sp in abstract if lead["code"] in sp["text"].upper()
                     and re.search(r"\b" + re.escape(lead["name"]) + r"\b", sp["text"].upper())]
            methods = [sp for sp in abstract if re.search(
                r"^(?:methods|design):|\b(?:randomly assigned|we enrolled|primary (?:efficacy |safety )?"
                r"(?:outcome|end ?point) was)\b", sp["text"], re.I)]
            results = [sp for sp in abstract if re.search(
                r"\b(?:hazard ratio|risk ratio|relative risk|odds ratio|confidence interval|CI)\b", sp["text"], re.I)]
            if label and methods and results:
                chosen = label[:1] + methods[:4] + results[:2] + abstract[-2:]
                found[key] = list({sp["id"]: sp for sp in chosen}.values())
    return found


def with_identifier(s, sentence):
    """Attach the actual registration line to claims citing a matching named report."""
    blocks = next((e["trial_blocks"] for e in reversed(s.events) if e.get("trial_blocks")), {})
    if not blocks:
        return sentence
    cited = {s.spans[i]["key"] for i in sentence["spans"]}
    extra = []
    for event in s.events:
        if event.get("tag") != "SEARCH_REGISTRY":
            continue
        for lead in event.get("leads", []):
            k = lead.get("candidate")
            if k not in cited or not re.search(r"\b" + re.escape(lead["name"]) + r"\b", sentence["text"], re.I):
                continue
            for sid in blocks.get(k, []):
                text = s.spans[sid]["text"].upper()
                if sid in s.evidence and lead["name"] in text and lead["code"] in text:
                    extra.append(sid)
                    break
    return dict(sentence, spans=list(dict.fromkeys(sentence["spans"] + extra))) if extra else sentence


_RATIO = re.compile(
    r"(?P<measure>\b[\w-]+-to-[\w-]+ ratio) (?P<units>\(with [^()\d]{1,70} measured in [\w-]+ "
    r"and [^()\d]{1,70} measured in [\w-]+\)) (?P<value>of (?:at least |at most )?"
    r"\d+(?:\.\d+)?(?: to \d+(?:\.\d+)?)?)(?![\d.]*\d)", re.I)


def restore_units(s, sentence):
    """Restore a missing two-part unit definition only at an exact ratio and threshold match."""
    text = sentence["text"]
    replacements = defaultdict(set)
    for sid in sentence["spans"]:
        for match in _RATIO.finditer(s.spans[sid]["text"]):
            original = match["measure"] + " " + match["value"]
            replacements[original].add(match.group())
    for original, values in replacements.items():
        if len(values) == 1 and text.count(original) == 1:
            pattern = r"\b" + re.escape(original) + r"(?![\d.]*\d|\s*(?:%|to \d|[a-z]+/))"
            text = re.sub(pattern, lambda _: next(iter(values)), text)
    return dict(sentence, text=text)
