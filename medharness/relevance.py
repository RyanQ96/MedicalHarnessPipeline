"""Conservative promotions from the admitted pool, using only the question and reports."""
from collections import Counter
import re
import time

from . import primary, registry
from .pipeline import stems

# Keep identifiers intact. Stemming or splitting a numbered symbol can match a different target.
_SYMBOL = re.compile(r"\b[A-Za-z]+-?\d+[A-Za-z0-9]*\b")
_GENERIC = set(stems("""
    compare report identify result trial randomized randomised clinical primary evidence effect
    response outcome change difference control placebo treatment intervention analysis group arm
    month year median mean percentage incidence rate confidence interval significant risk survival
    population severe disease high adverse event follow overall function role loss increase decrease
    mice mouse animal model cell tissue protein gene receptor mutation knockout deletion expression
    growth mass development normal after before during
"""))
_DERIVED = re.compile(r"\b(?:sub[- ]?(?:group|cohort|study|analysis)|secondary analys\w*|"
                      r"extension|indirect comparison|exploratory analys\w*|pooled|protocol)\b", re.I)
_FINDING = re.compile(r"\b(?:we (?:found|observed|demonstrat\w*|show\w*|identified)|"
                      r"showed|increased|reduced|decreased|observed|significantly|caused)\b", re.I)
_RESULTS = re.compile(r"\b(?:results|findings):", re.I)
_TRIAL = re.compile(r"\b(?:randomi[sz]ed|placebo|RCTs?)\b", re.I)


def _terms(text):
    return {w for w in stems(text) if len(w) >= 3 and not w.isdigit()} - _GENERIC


def _original(d):
    title = d.get("title", "")
    return (d.get("pmid") and title and d.get("abstract")
            and not primary._EXCLUDE.intersection(d.get("pub_types", []))
            and not primary._DERIVED.search(title) and not _DERIVED.search(title))


def select(s, chosen):
    """Keep the leading half and anchored originals. Require a subject and a finding."""
    start = time.time()
    question = s.question
    terms = _terms(question)
    symbols = set(_SYMBOL.findall(question.lower()))
    trial = bool(_TRIAL.search(question))
    # Consensus among the existing titles corroborates a subject even for unnumbered names.
    support = Counter(w for k in chosen for w in _terms(s.docs[k]["title"]) & terms)
    subjects = {w for w, n in support.items() if len(w) >= 6 and n >= max(2, len(chosen) // 2)}
    repeated = {w for w, n in Counter(stems(question)).items() if n > 1 and w in subjects}
    identities = {k: primary._signals(s.docs[k], question) for k in chosen if _original(s.docs[k])}
    used = set().union(*identities.values())
    # Avoid chasing near-duplicates when two originals already discuss the same symbol.
    covered = Counter(x for k in identities for x in set(_SYMBOL.findall(s.docs[k]["abstract"].lower())))
    named = bool(used or registry._CODE.search(question))
    ranked = {}
    for k, d in s.docs.items():
        if not _original(d):
            continue
        words = _terms(d["title"])
        title = words & terms
        if not title:
            continue
        abstract = d["abstract"]
        ids = primary._signals(d, question)
        if named and not ids:
            continue
        if trial and "Randomized Controlled Trial" not in d.get("pub_types", []):
            continue
        mentions = Counter(_SYMBOL.findall(abstract.lower()))
        matched = symbols.intersection(mentions)
        # Without an identifier require the trial title itself to focus on the comparison.
        concentration = len(title) / len(words)
        if not ids:
            if trial and not matched and concentration < 0.5:
                continue
            if len(title) < 2 or not subjects.intersection(title):
                continue
            if repeated and not repeated.intersection(title):
                continue
            # A single incidental mention needs corroboration from an existing original.
            if symbols and not any(covered[x] < 2 and covered[x] + mentions[x] >= 2 for x in matched):
                continue
            if trial and not (re.search(r"\brandomly assigned\b", abstract, re.I)
                              and re.search(r"\bprimary\b", abstract, re.I)):
                continue
        section = _RESULTS.split(abstract, maxsplit=1)
        if len(section) == 1 and not _FINDING.search(abstract):
            continue
        findings = _terms(section[-1]) & terms
        if not findings:
            continue
        overlap = _terms(abstract) & terms
        score = (len(overlap) + len(title) + len(findings)) / max(1, len(terms))
        if not ids and score < (0.6 if matched else 1.0):
            continue
        # Reward titles concentrated on the question rather than incidental mentions.
        score += concentration
        ranked[k] = (score + 2 * bool(ids), ids, matched or (subjects & title))

    keep = (len(chosen) + 1) // 2
    tail = [k for k in chosen[keep:] if not identities.get(k) and k not in ranked]
    promotions = {}
    for k in sorted(ranked, key=lambda key: (-ranked[key][0], key)):
        if not tail or len(promotions) >= 2:
            break
        score, ids, hits = ranked[k]
        if k in chosen or (ids and not ids - used) or (not ids and promotions):
            continue
        victim = min(reversed(tail), key=lambda key: (
            bool(_original(s.docs[key])), len(_terms(s.docs[key]["title"]) & terms)))
        tail.remove(victim)
        used.update(ids)
        promotions[k] = dict(identity=sorted(ids), subjects=sorted(hits), score=round(score, 6),
                             replaces=victim)
    dropped = {p["replaces"] for p in promotions.values()}
    keys = chosen[:keep] + list(promotions) + [k for k in chosen[keep:] if k not in dropped]
    s.log("relevance_selection", start, before=chosen, keys=keys, promotions=promotions, eligible=len(ranked))
    return keys
