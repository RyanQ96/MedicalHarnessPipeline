"""Rank sentences with article context, reserving room for results and their scope."""
import re

_RESULT = re.compile(r"\b(?:results?|findings|conclusions?|showed|found|observed|associated|"
                     r"significant|increased|decreased|improved|reduced|pooled|uncertain|"
                     r"confidence interval|heterogeneity|sensitivity|specificity)\b|\d[.%]|\bCI\b", re.I)
_SETUP = re.compile(r"^(?:objectives?|aims?|background|purpose|methods?|introduction|data sources?)\s*:", re.I)
_SYNTHESIS = re.compile(r"\b(?:systematic review|meta.analysis|guideline)\b", re.I)


def rank_spans(encoder, state, docs, candidates, lexical, cfg):
    """Rerank a shortlist, including abstract sentences missed by lexical matching.

    The encoder sees the title as context but only the sentence can be cited.
    Keep the original order as the stable tie-break and for displaying results.
    """
    order = {d["key"]: i for i, d in enumerate(docs)}
    synthesis = {d["key"] for d in docs if _SYNTHESIS.search(" ".join([d["title"], *d["pub_types"]]))}
    body = [sp for sp in candidates if sp["view"] != "title"]

    def study(sp):
        return 1 / (1 + order[sp["key"]] / 5) + 0.35 * (sp["key"] in synthesis)

    def result(sp):
        text = sp["text"]
        if _SETUP.search(text):
            return -1
        return int(bool(_RESULT.search(text) or _RESULT.search(sp["section"])))

    # Include result sentences even when their entities appear only in a preceding sentence.
    scores = {sp["id"]: lexical(sp) for sp in body}
    peak = max(scores.values(), default=0) or 1

    def shortlist_score(sp):
        return study(sp) + 0.4 * result(sp) + scores[sp["id"]] / peak

    pool = sorted(body, key=shortlist_score, reverse=True)[:cfg["sentence_depth"]]
    contexts = [state.docs[sp["key"]]["title"] + " " + sp["text"] for sp in pool]
    logits = encoder.score(state.question, contexts)
    neural = dict(zip((sp["id"] for sp in pool), logits, strict=True))
    # Use ranks because the scale of MedCPT logits varies across questions.
    ranks = {sid: i for i, sid in enumerate(sorted(neural, key=neural.get, reverse=True))}

    def combined(sp):
        return shortlist_score(sp) + 1 / (1 + ranks[sp["id"]] / 35) + 0.3 * result(sp)

    return sorted(pool, key=combined, reverse=True), neural


def context_spans(docs, candidates, lexical, cfg):
    """Keep neighboring abstract results together instead of ranking every sentence independently.

    Use an article's abstract for study context and the tail for results and limitations.
    Spend remaining slots on high-overlap passages, deduplicating abstract/full-text repeats.
    """
    by_key = {d["key"]: [] for d in docs}
    for sp in candidates:
        if sp["view"] == "abstract":
            by_key[sp["key"]].append(sp)
    keys = [k for k, group in by_key.items() if group]
    syntheses = {d["key"] for d in docs if _SYNTHESIS.search(" ".join([d["title"], *d["pub_types"]]))}
    # Up to two reviews in the leading articles get priority for detailed reading.
    studies = list(dict.fromkeys([k for k in keys[:10] if k in syntheses][:2] + keys))
    priority = []
    for key in studies[:cfg["context_docs"]]:
        group = by_key[key]
        start = next((i for i, sp in enumerate(group)
                      if re.match(r"^(results?|findings|main results?)\s*:", sp["text"], re.I)), None)
        tail = group[start:] if start is not None else group[-7:]
        setup = sorted(group[:-len(tail)], key=lexical, reverse=True)
        priority.extend(tail[-(cfg["max_per_doc"] - 2):] + setup[:2])
    extra = sorted((sp for sp in candidates if sp["view"] != "title" and lexical(sp) > 0),
                   key=lexical, reverse=True)
    seen, ranked = set(), []
    for sp in priority + extra:
        key = (sp["key"], sp["text"])
        if key not in seen:
            ranked.append(sp)
            seen.add(key)
    return ranked
