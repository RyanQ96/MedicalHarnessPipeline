"""Offer original studies from the admitted pool before allocating the reading window.

Question cues may nominate a paper for reading. They never label a finding.
"""
from collections import Counter
import math
import re
import time

from . import registry
from .pipeline import stems

_NAME = re.compile(r"(?<![\w-])[A-Z][A-Z0-9]{2,}(?:-[A-Z0-9]+)*(?: (?:\d+[a-z]?|[IVX]+))?(?![\w-])")
_REGISTRATION = re.compile(r"\s+(?:trial\s+)?(?:registration|ClinicalTrials\.gov|Current Controlled Trials)\b")

_EXCLUDE = {"Review", "Systematic Review", "Meta-Analysis", "Editorial", "Comment",
            "Letter", "Retracted Publication", "Clinical Trial Protocol"}
_DERIVED = re.compile(r"\b(?:protocol|meta.analysis|review|pooled analysis|post.hoc|"
                      r"secondary analysis|subanalysis|subgroup analysis|rationale and design)\b", re.I)
_RESULT = re.compile(r"\b(?:results|we (?:show|found|report|demonstrat)\w*|"
                     r"increased|decreased|reduced|induced|compared|observed|"
                     r"confidence interval|significant\w*)\b", re.I)
_TRIAL = re.compile(r"\b(?:randomi[sz]ed|randomly assigned|double.blind)\b", re.I)


def _signals(doc, question):
    """Exact registration, registered short name or explicit lead author, only for ranking."""
    abstract = doc["abstract"]
    codes = set(registry._CODE.findall(abstract.upper()))
    shared = codes & set(registry._CODE.findall(question.upper()))
    if codes:
        names = set(_NAME.findall(question))
        shared.update(m.group() for m in _NAME.finditer(abstract)
                      if m.group() in names and _REGISTRATION.match(abstract, m.end()))
    first = (doc.get("authors") or [""])[0].split()
    if first and re.search(r"\b" + re.escape(first[0]) + r"\b", question) and len(first[0]) >= 2:
        shared.add(first[0])
    return shared


def promote(s, chosen, limit=2):
    """Replace at most two tail seats. Keep the leading half and already matched reports."""
    start = time.time()
    terms = {w for w in stems(s.question) if len(w) >= 3}
    titles = {k: set(stems(doc["title"])) & terms for k, doc in s.docs.items()
              if doc.get("pmid") and doc.get("abstract") and doc.get("title")}
    df = Counter(w for hits in titles.values() for w in hits)
    weights = {w: 1 + math.log((1 + len(titles)) / (1 + df[w])) for w in terms}
    total = sum(weights.values()) or 1
    ranked, cues = {}, {}
    for key, hits in titles.items():
        d = s.docs[key]
        types = set(d.get("pub_types", []))
        if types & _EXCLUDE or _DERIVED.search(d["title"]):
            continue
        ids = _signals(d, s.question)
        if len(hits) < (1 if ids else 2):
            continue
        text = d["abstract"]
        trial = "Randomized Controlled Trial" in types or bool(_TRIAL.search(text))
        if not (_RESULT.search(text) or trial):
            continue
        overlap = terms & set(stems(text))
        score = (sum(weights[w] for w in sorted(hits)) +
                 0.5 * sum(weights[w] for w in sorted(overlap))) / total
        if not ids and score < 0.32:
            continue
        cues[key] = ids
        ranked[key] = score + 2 * bool(ids) + 0.12 * trial
    keep = (len(chosen) + 1) // 2
    remaining = [k for k in chosen[keep:] if not cues.get(k)]
    used = set().union(*(cues.get(k, set()) for k in chosen))
    additions, dropped, reasons = [], [], {}
    for k in sorted(ranked, key=lambda x: (-ranked[x], x)):
        if not remaining or len(additions) >= limit:
            break
        if k in chosen or (cues[k] and not cues[k] - used):
            continue
        victim = min(reversed(remaining), key=lambda x: ranked.get(x, 0))
        if ranked[k] <= ranked.get(victim, 0):
            continue
        remaining.remove(victim)
        additions.append(k)
        dropped.append(victim)
        used.update(cues[k])
        reasons[k] = dict(identity=sorted(cues[k]), score=round(ranked[k], 6), replaces=victim)
    keys = chosen[:keep] + additions + [k for k in chosen[keep:] if k not in dropped]
    s.log("primary_selection", start, before=chosen, keys=keys, promotions=reasons, eligible=len(ranked))
    return keys
