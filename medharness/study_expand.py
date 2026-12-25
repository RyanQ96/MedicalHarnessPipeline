"""Offer missing primary trial reports for rereading, using only admitted PubMed records."""
import re
import time

from . import primary, registry, relevance


# Capitalized multiword names and exact, versioned short names are only search leads.
_LONG = re.compile(r"\b(?!(?:The|In|What|Compare|Did|How|For)\b)"
                   r"(?:[A-Z][a-z][\w-]* (?:of |the |and |in |for |to )*){2,}?(?:Trial|Study)\b"
                   r"(?: (?:\d+[a-z]?|[IVX]+)\b)?")
_DESCRIPTORS = relevance._terms("controlled placebo blind double open label")
_VERSION = r"(?:\d+[a-zA-Z]?|[IVX]+)"
_YEAR = re.compile(r"\b(?:published (?:in )?|(?:the |from )(?=[\w ,/-]{0,80}\b(?:papers?|reports?)\b))"
                   r"((?:19|20)\d{2})\b", re.I)
_STUDY = re.compile(r"\b(?:trials?|study|studies|reports?|randomi[sz]\w*|RCTs?)\b", re.I)
_METHODS = re.compile(r"\b(?:methods?|design(?:, setting, and participants)?|interventions?):", re.I)
_DESIGN = re.compile(r"\b(?:randomly (?:assigned|allocated)|(?:we|were) randomi[sz]ed|"
                     r"primary (?:efficacy |safety )?(?:outcome|end[- ]?point))\b", re.I)
_LATER = re.compile(r"\b(?:post[- ]?hoc|secondary analys\w*|subgroup analys\w*|"
                    r"pooled analys\w*|exploratory analys\w*|previously (?:reported|published)|"
                    r"longer[- ]term outcomes|since the primary analysis)\b", re.I)
_FOLLOWUP = re.compile(r"\b(?:follow[- ]?up|long[- ]term|updated|approval summary)\b", re.I)
_TRIAL = re.compile(r"\s+(?:(?:randomi[sz]ed|clinical|controlled|phase [\dIVX]+) )*(?:study|trial)\b", re.I)
_REG = re.compile(r"\s+(?:\(|\(?(?:trial )?(?:registration|ClinicalTrials\.gov|Current Controlled Trials)\b"
                  r"[\w :,()#/-]{0,45}?)" + registry._CODE.pattern, re.I)


def _anchor(name, title, methods, abstract, codes, explicit):
    """Require a self-identification. Never infer an alias from a different paper."""
    if registry._CODE.fullmatch(name):
        return "identifier" if codes == {name.upper()} else None
    long = bool(_LONG.fullmatch(name))
    literal = re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w-]| " + _VERSION + r"\b)",
                         re.I if long else 0)
    family = re.sub(r"[- ]" + _VERSION + r"$", "", name)
    variants = re.findall(r"(?<![\w-])" + re.escape(family) + r"[- ]" + _VERSION + r"(?![\w-])",
                          title + " " + abstract)
    if any(v != name for v in variants):
        return None
    for match in literal.finditer(abstract):
        if len(codes) == 1 and _REG.match(abstract, match.end()):
            return "registration"
    for source, text in (("title", title), ("methods", methods)):
        for match in literal.finditer(text):
            before, after = text[:match.start()], text[match.end():]
            if (long or _TRIAL.match(after)
                    or re.search(r"\b(?:trial|study) [(\[]?$", before, re.I)
                    or (not before and re.match(r": (?:a |an )?randomi[sz]ed\b", after, re.I))
                    or (explicit and source == "title" and (not before or before.endswith("(")))
                    or (explicit and source == "methods" and re.search(r"\bin (?:the )?$", before, re.I)
                        and re.match(r", (?:we|patients|participants)\b", after, re.I))):
                return source
    return None


def _report(d, years):
    """Exclude secondary work even when indexed as a randomized controlled trial."""
    if not relevance._original(d) or (years and str(d.get("year")) not in years):
        return None
    if registry._SECONDARY.search(d["title"]) or _FOLLOWUP.search(d["title"]):
        return None
    sections = relevance._RESULTS.split(d["abstract"], maxsplit=1)
    design = sections[0]
    if _LATER.search(design) or not _DESIGN.search(design):
        return None
    if not ("Randomized Controlled Trial" in d.get("pub_types", []) or primary._TRIAL.search(design)):
        return None
    if not re.search(r"(?<![\w-])\d", sections[-1]):
        return None
    if len(sections) == 1 and not primary._RESULT.search(design):
        return None
    # A registration cited only in the introduction may identify a prior trial.
    header = _METHODS.search(design)
    offset = header.end() if header else 0
    return design[offset:], sections[-1], d["abstract"][offset:]


def expand(s, keys):
    """Return up to two extra keys, without changing the original reading window."""
    start = time.time()
    added = additions(s, keys)
    s.log("study_expand", start, added=list(added), reasons=added)
    return list(added)


def additions(s, keys):
    """Compute the named-study supplement without logging or opening a report."""
    names = [m.group() for m in _LONG.finditer(s.question)
             if relevance._terms(m.group()) - _DESCRIPTORS]
    short = list(primary._NAME.finditer(s.question))
    explicit = {m.group() for m in short if _TRIAL.match(s.question, m.end())}
    names.extend(m.group() for m in short)
    names.extend(registry._CODE.findall(s.question))
    leads = {name: {} for name in sorted(set(names), key=lambda n: (s.question.index(n), n))}
    years = set(_YEAR.findall(s.question))
    clinical = _STUDY.search(s.question)
    terms = relevance._terms(s.question)
    if leads:
        for key, d in s.docs.items():
            text = ((d.get("title") or "") + " " + (d.get("abstract") or "")).upper()
            if not any(name.upper() in text for name in leads):
                continue
            report = _report(d, years)
            if report is None:
                continue
            methods, findings, body = report
            codes = set(registry._CODE.findall(body.upper()))
            if len(codes) > 1:
                continue
            for name, candidates in leads.items():
                anchor = _anchor(name, d["title"], methods, body, codes, name in explicit)
                if not anchor or (not clinical and anchor in ("title", "methods")):
                    continue
                # Rank anchored reports by topical overlap, counting findings twice.
                score = len(terms & relevance._terms(d["abstract"])) + len(terms & relevance._terms(findings))
                candidates[key] = dict(name=name, anchor=anchor, score=score, code=next(iter(codes), None))

    added = {}
    covered = set(keys)
    for candidates in leads.values():
        if not candidates or candidates.keys() & covered:
            continue
        # A short label may be reused across trials. Avoid resolving a collision by document order.
        if len({c["code"] for c in candidates.values() if c["code"]}) > 1:
            continue
        best = max(c["score"] for c in candidates.values())
        winners = [k for k, c in candidates.items() if c["score"] == best]
        if len(winners) == 1:
            key, = winners
            added[key] = candidates[key]
        if len(added) == 2:
            break
    return added
