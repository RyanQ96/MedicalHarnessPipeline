"""Rerank already admitted abstracts for complementary, direct evidence."""
from collections import Counter
import math
import re
import time

from . import primary, relevance, study_expand
from .pipeline import stems


_NULL = re.compile(r"\b(?:did not|no (?:significant |statistically significant )?difference|"
                   r"not significant\w*|failed to|unchanged|unaffected|no effect)\b", re.I)
_RANGE = re.compile(r"\b(\d+)\s*(?:[-–]|to)\s*(\d+)\b", re.I)
_TRIAL = re.compile(r"\b(?:trials?|randomi[sz]\w+|placebo|RCTs?)\b", re.I)
_STOP = set(stems("give did also two three separate versus tell describe among use compare report"))


def _terms(text):
    return relevance._terms(text) - _STOP


def select(s, eligible, *, complementary=False) -> list[str]:
    """Choose up to eight abstracts. At most three require a fresh reading."""
    start = time.time()
    before = next((e["papers"] for e in reversed(s.events) if e["stage"] == "report_merge"), [])
    accepted = {e["key"] for e in s.events if e["stage"] in ("report_check", "study_check")
                and e.get("accepted")}
    facets = [words for f in s.plan.get("facets", []) if (words := _terms(f))]
    question = _terms(s.question)
    vocab = question.union(*facets)
    trial = bool(_TRIAL.search(s.question))
    years = set(study_expand._YEAR.findall(s.question))
    limits = set(_RANGE.findall(s.question))
    names = {word for name in re.findall(r"\b[A-Z]{3,}\b", s.question) for word in _terms(name)}
    # Keep modifiers such as species and experimental conditions in title phrases.
    terms = stems(s.question)
    pairs = {(a, b) for a, b in zip(terms, terms[1:]) if a not in question or b not in question}
    titles = {k: _terms(d["title"]) for k, d in s.docs.items() if eligible(d) and relevance._original(d)}
    df = Counter(w for words in titles.values() for w in words & vocab)
    weight = {w: 1 + math.log((len(titles) + 1) / (1 + df[w])) for w in vocab}

    def mass(words):
        return sum(weight[w] for w in sorted(words))

    scores, matches, nulls = {}, {}, set()
    for key, title in titles.items():
        d = s.docs[key]
        hits = title & question
        if not hits and key not in before:
            continue
        abstract = d["abstract"]
        sections = relevance._RESULTS.split(abstract, maxsplit=1)
        body = _terms(sections[0]) & vocab
        results = (_terms(sections[1]) & vocab) if len(sections) > 1 else body
        words = (title & vocab) | body | results
        # An ordinary lowercase word is weak evidence for a capitalized trial name.
        if names & words:
            literal = _terms(" ".join(re.findall(r"\b[A-Z]{3,}\b", d["title"] + " " + abstract)))
            words -= names - literal
            hits &= words
            results &= words
        # A reused acronym alone does not establish a topical match.
        if len(words & question) < min(3, len(question)):
            continue
        if key not in before and not (results and (len(sections) > 1 or primary._RESULT.search(abstract))):
            continue
        direct = "Randomized Controlled Trial" in d.get("pub_types", [])
        design = bool(study_expand._DESIGN.search(sections[0]))
        later = bool(study_expand._LATER.search(sections[0]))
        if _NULL.search(sections[-1]):
            nulls.add(key)
        score = (mass(words & question) + .6 * mass(results & question) + mass(hits)) / (mass(question) or 1)
        score += .35 * len(hits) / max(1, len(title))
        if trial:
            primary_endpoint = re.search(r"\b(?:primary|main) (?:outcome|end[- ]?point)", abstract, re.I)
            score += .32 * direct + .2 * design + .2 * bool(primary_endpoint)
        if years and str(d.get("year")) in years:
            score += .5
        title_terms = stems(d["title"])
        score += .1 * len(pairs.intersection(zip(title_terms, title_terms[1:])))
        if limits and limits.intersection(_RANGE.findall(abstract)):
            score += .35
        score -= .45 * later
        score += .12 * (key in before) + .65 * (key in accepted)
        matches[key] = [mass(f & words) / mass(f) for f in facets]
        scores[key] = score + .9 * max(matches[key], default=0.)

    papers, added = [], []
    covered = [0.] * len(facets)
    while len(papers) < 8:
        def rank(k):
            gains = [max(0., value - prev) for value, prev in zip(matches[k], covered)]
            gain = max(gains, default=0.) + sum(gains) / max(1, len(facets))
            counter = k in nulls and nulls.isdisjoint(papers)
            return (-(scores[k] + .8 * gain + .1 * counter), k)

        best = min((k for k in scores if k not in papers and (k in before or len(added) < 3)),
                   key=rank, default=None)
        if best is None:
            break
        papers.append(best)
        if best not in before:
            added.append(best)
        covered = [max(a, b) for a, b in zip(covered, matches[best])]
    extra = {}
    if complementary:
        from .complementary import choose
        visible = {key: {field: d.get(field) for field in ("pmid", "title", "abstract", "year", "pub_types")}
                   for key, d in s.docs.items()}
        prior = {e["key"] for e in s.events if e["stage"] == "report_read"}
        papers, audit = choose(s.question, s.plan.get("facets", []), visible, prior, before,
                               papers, scores, matches, _terms)
        added = [k for k in papers if k not in before]
        if papers:
            covered = [max(col) for col in zip(*(matches[k] for k in papers))]
        extra["complementary"] = audit
    s.log("scope_selection", start, papers=papers, before=before, added=added,
          removed=[k for k in before if k not in papers], candidates=len(scores),
          facet_coverage=[round(v, 3) for v in covered], **extra)
    return papers
