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


def context_spans(docs, candidates, lexical, cfg, trials=()):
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
    if cfg.get("complementary"):
        studies = keys
    priority = []
    for key in studies[:cfg["context_docs"]]:
        group = by_key[key]
        start = next((i for i, sp in enumerate(group)
                      if re.match(r"^(results?|findings|main results?)\s*:", sp["text"], re.I)), None)
        tail = group[start:] if start is not None else group[-7:]
        setup = sorted(group[:-len(tail)], key=lexical, reverse=True)
        if key in trials:
            # Retain arm assignment and outcome definitions even if lexical overlap is weak.
            methods = [sp for sp in group if re.search(
                r"\b(randomly assigned|assigned .* to|randomi[sz]ed|primary (?:efficacy |safety )?"
                r"(?:outcome|end ?point)|placebo)\b", sp["text"], re.I)]
            priority.extend(methods[:4])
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


def complementary_order(docs, state):
    """Reserve reading slots for direct neural matches and newer evidence.

    Use within-pool publication dates, without an absolute date cutoff. Keep
    both the leading fusion result and the leading cross-encoder result.
    """
    from .pipeline import stems

    event = next(e for e in state.events if e["stage"] == "retrieve")
    rerank = event.get("rerank") or {}
    logits = dict(zip(rerank.get("keys", []), rerank.get("logits", []), strict=True))
    candidates = [d for d in docs if d["abstract"]]
    if not candidates or not logits:
        return docs
    first = {d["key"]: i for i, d in enumerate(candidates)}
    neural = sorted(candidates, key=lambda d: -logits.get(d["key"], float("-inf")))
    semantic = {d["key"]: i for i, d in enumerate(neural)}
    latest = max((d["year"] or 0 for d in candidates))
    question = set(stems(state.question))

    def priority(d):
        title = set(stems(d["title"]))
        topical = len(title & question) / max(1, len(question))
        rank = first[d["key"]]
        relative = 1 / (1 + (latest - (d["year"] or 0)) / 3) if d["year"] else 0
        return (topical + 0.55 * relative + 0.35 / (1 + rank / 8)
                + 0.3 / (1 + semantic[d["key"]] / 8))

    ranked = sorted(candidates, key=priority, reverse=True)
    preferred = [neural[0], candidates[0], *ranked]
    return list({d["key"]: d for d in preferred + docs}.values())


def trial_order(docs, question):
    """Read original randomized comparisons first when the question explicitly asks for them."""
    from .pipeline import stems

    if not re.search(r"\b(trials?|randomi[sz]ed|comparators?|RCTs?)\b", question, re.I):
        return docs, set()
    if re.search(r"\b(pooled|meta-analysis|systematic review)\b", question, re.I):
        return docs, set()
    trials = [d for d in docs if "Randomized Controlled Trial" in d["pub_types"]
              and re.search(r"\brandom(?:ly|i[sz]ed|i[sz]ation)\b", d["abstract"], re.I)
              and not re.search(r"\b(protocol|design and rationale|rationale and design)\b", d["title"], re.I)]
    # Prefer the primary report over a subgroup paper unless the question asks for a subgroup.
    if not re.search(r"\b(subgroups?|secondary analysis|post.hoc|prior history)\b", question, re.I):
        primary = [d for d in trials if not re.search(r"\b(subgroups?|subanalysis|secondary analysis|"
                                                      r"post.hoc|substudy)\b", d["title"], re.I)]
        if primary:
            trials = primary
    targets = set(stems(question))
    chosen = []
    while trials and len(chosen) < 2:
        def relevance(doc):
            title = set(stems(doc["title"]))
            return len(targets & title) / max(1, len(title)) ** 0.5

        best = max(trials, key=relevance)
        overlap = targets.intersection(stems(best["title"]))
        if not overlap:
            break
        chosen.append(best)
        targets -= overlap
        trials.remove(best)
    ids = {d["key"] for d in chosen}
    return chosen + [d for d in docs if d["key"] not in ids], ids
