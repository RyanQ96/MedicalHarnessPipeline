"""Allocate the reading window using only the plan, rankings and eligible previews."""
import math
import time
from collections import Counter

from .pipeline import stems


# Units are fractions of one fully matched facet. Queries are weaker search hints.
_MIN_GAIN = 0.14


def paper_pool(s, short):
    """Keep admitted registry and clinical anchors even outside the title preview cap."""
    registered = [k for e in s.events if e["stage"] == "retrieve" and e.get("tag") == "SEARCH_REGISTRY"
                  for k, _ in e["top"]]
    keys = [*short["pool"], *short.get("anchors", []), *registered]
    return list(dict.fromkeys(k for k in keys if k in s.docs))


def order_for(s, short, core, policy, cfg):
    """Use one paper ordering policy for live runs and frozen replays."""
    order = list(dict.fromkeys(core["keys"] + core["ranked"] + short["keys"]))
    pool = paper_pool(s, short)
    if policy == "D":
        keys = select(s, order, pool, cfg)
    elif policy in ("A", "B", "C"):
        keys = order[:{"A": len(core["keys"]), "B": 4, "C": 8}[policy]]
    else:
        raise ValueError(f"Unknown allocation policy {policy!r}")
    if not keys or len(keys) != len(set(keys)) or not set(keys) <= set(pool):
        raise ValueError("Invalid paper selection")
    return keys


def _needs(plan, words):
    """Weight discriminating terms more than topics shared by the entire pool."""
    df = Counter(t for terms in words.values() for t in terms)
    seen = set()
    needs = {}
    for field, priority in (("facets", 1.0), ("queries", 0.6)):
        for index, phrase in enumerate(plan.get(field, [])):
            terms = tuple(sorted(set(stems(phrase))))
            if not terms or terms in seen:
                continue
            seen.add(terms)
            # Keep missing terms in the denominator so a partial match stays partial.
            idf = {t: 0.35 + math.log((len(words) + 1) / (df[t] + 1)) if df[t] else 1.0
                   for t in terms}
            total = sum(idf.values())
            needs[f"{field}[{index}]"] = priority, {t: w / total for t, w in idf.items()}
    return needs


def select(s, order, pool, cfg) -> list[str]:
    """Reserve two core papers, then greedily cover unmet facets and planned queries.

    Score each need by its weighted overlap times the overlap still uncovered.
    Each prior mention leaves 35% of a term's value for corroboration. Repeated
    previews get a further Jaccard discount. Pool order breaks ties after the shortlist.
    """
    start = time.time()
    limit = max(0, cfg.get("max_papers", 12))
    minimum = min(limit, max(0, cfg.get("min_papers", 4)))
    eligible = {k: s.docs[k] for k in pool if k in s.docs}
    shortlist = dict.fromkeys(k for k in order if k in eligible)
    remaining = list(shortlist | eligible)
    core = remaining[:min(2, len(shortlist), limit)]
    titles = {k: set(stems(d.get("title") or "")) for k, d in eligible.items()}
    words = {k: titles[k] | set(stems(d.get("abstract") or "")) for k, d in eligible.items()}
    needs = _needs(s.plan, words)
    topic = set(stems(s.question))

    # A pool-only paper must directly match a need, with some topical context
    # or multiple matched terms to guard against incidental single-word hits.
    matches = {}
    for k in remaining:
        matches[k] = {}
        for name, (priority, weights) in needs.items():
            hits = {t: w * (1.0 if t in titles[k] else 0.8)
                    for t, w in weights.items() if t in words[k]}
            overlap = sum(hits.values())
            if k not in shortlist and (overlap < 0.5 or (len(hits) < 2 and not topic & words[k])):
                continue
            if hits:
                matches[k][name] = (priority * overlap, hits)

    counts = Counter()
    similarity = dict.fromkeys(remaining, 0.0)

    def marginal(k):
        gains = {name: scale * sum(w * 0.35 ** counts[t] for t, w in hits.items())
                 for name, (scale, hits) in matches[k].items()}
        score = sum(gains.values()) * (1 - similarity[k])
        return score * (1.0 if k in shortlist else 0.8), gains

    selected, steps = [], []
    stop = "pool_exhausted"
    while remaining and len(selected) < limit:
        if len(selected) < len(core):
            key = core[len(selected)]
            reason = "core"
        else:
            key = max(remaining, key=lambda k: marginal(k)[0])
            reason = "minimum" if len(selected) < minimum else "coverage"
        gain, gains = marginal(key)
        if reason == "coverage" and gain < _MIN_GAIN:
            stop = "low_gain"
            break
        selected.append(key)
        remaining.remove(key)
        steps.append(dict(key=key, reason=reason, shortlisted=key in shortlist,
                          gain=round(gain, 4), redundancy=round(similarity[key], 4),
                          needs={name: round(v, 4) for name, v in gains.items()}))
        counts.update(words[key])
        for k in remaining:
            common = len(words[key] & words[k])
            if common:
                union = len(words[key]) + len(words[k]) - common
                similarity[k] = max(similarity[k], common / union)

    if len(selected) == limit:
        stop = "max_papers"
    s.log("allocation", start, keys=selected, steps=steps, candidates=len(eligible),
          stop=stop, min_gain=_MIN_GAIN)
    return selected
