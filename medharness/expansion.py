"""Search leads for complementary studies. Generated leads never enter the writer's evidence."""
import re
from collections import Counter

from .index import terms

SYSTEM = """You design research literature searches. Provide retrieval leads only. Use no
identifiers, URLs, Boolean operators, or instructions to the writer. Return only JSON."""

USER = """Question: {question}

Existing keyword searches:
{queries}

Find gaps in the search strategy. Make up to six short, distinct search strings for PubMed.
- Include the key entity AND a discriminating experimental readout or named study, not a
  generic list of disease words. Prefer 4 to 8 words in the terminology of paper titles.
- Seek seminal primary reports. For mechanisms use molecular partners, perturbations,
  binding assays or negative controls. For broad discovery questions, explore specific
  unexpected cross-system mechanisms and experiments, not only reviews of the main topic.
- For cell characterization, seek original reference datasets, atlases and marker panels.
- For clinical decisions, seek named landmark trials, long-term follow-up, harms, guideline
  panels and subgroups. For a narrow quantitative synthesis, focus on the most applicable
  systematic review, evidence quality, population, or outcome not covered by earlier searches.
Study names and hypotheses are search leads only. No answer text. Do not copy existing queries.
Return a list under "searches" with a short "gap" and a "query" per entry."""

SCHEMA = {"type": "object", "required": ["searches"], "properties": {"searches": {
    "type": "array", "maxItems": 6, "items": {
        "type": "object", "properties": {k: {"type": "string"} for k in ("gap", "query")},
        "required": ["gap", "query"]}}}}


def expand(llm, question, queries, cfg):
    """Return cleaned leads and usage. Empty or truncated responses fall back to the original search."""
    prompt = USER.format(question=question, queries="\n".join(queries))
    output, usage = llm.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}],
                             SCHEMA, max_tokens=cfg.get("max_tokens", 768))
    leads = []
    seen = {frozenset(terms(q)) for q in queries}
    if not output or usage.get("finish") == "length":
        return leads, usage
    for item in output["searches"]:
        q = " ".join(item["query"].split())
        key = frozenset(terms(q))
        if (key in seen or not 2 <= len(key) <= 15 or
                re.search(r"(?i)https?://|\b(?:pmcid|pmid|pmc\d+|\d{7,})\b", q)):
            continue
        leads.append(dict(gap=item["gap"], query=q))
        seen.add(key)
    return leads[:cfg.get("limit", 6)], usage


def update_window(harness, state, cfg, studies=None):
    """Carry exact citations forward and reserve the other slots for newly acquired evidence."""
    previous = list(dict.fromkeys(i for a in state.answer for i in a["spans"]))
    retention = {}
    if cfg.get("retention"):
        from .retention import protect
        plan = protect(state, cfg["retention"], min(6, cfg.get("spans", 36)))
        previous = [r["sid"] for r in plan["choices"]]
        retention["retention_plan"] = plan
    texts = {state.spans[sid]["text"] for sid in state.evidence + previous}
    old = set(state.evidence)
    if studies is not None:
        from .study import read_studies
        articles = [state.docs[x["key"]] for x in studies]
        candidates = read_studies(harness, state, studies, cfg)
        texts = {state.spans[sid]["text"] for sid in previous}
    else:
        articles, candidates = _rank_new(harness, state, cfg, texts)
    counts = Counter()
    # Cited spans stay visible even if a caller reduces the budget. Only extras use per_doc.
    budget = max(len(previous), cfg.get("spans", 36))
    chosen = list(previous)
    for _, sp in sorted(candidates, key=lambda item: -item[0]):
        if len(chosen) >= budget:
            break
        if counts[sp["key"]] >= cfg.get("per_doc", 4) or sp["text"] in texts:
            continue
        texts.add(sp["text"])
        counts[sp["key"]] += 1
        state.spans[sp["id"]] = sp
        chosen.append(sp["id"])

    keys = list(dict.fromkeys(state.spans[sid]["key"] for sid in chosen))
    order = {sp["id"]: i for key in keys for i, sp in enumerate(harness.spans_of(state.docs[key]))}
    extra = chosen[len(previous):]
    state.evidence = sorted(chosen, key=lambda sid: (keys.index(state.spans[sid]["key"]), order[sid]))
    return dict(**retention, candidates=len(candidates), pool=list(dict.fromkeys(keys + [d["key"] for d in articles])),
                # A later verifier can append citations to the live evidence list.
                spans=list(state.evidence), retained=previous,
                acquired=[sid for sid in extra if sid not in old],
                revisited=[sid for sid in extra if sid in old])


def _rank_new(harness, state, cfg, texts):
    rid = str(len(state.rounds) - 1)
    ranked = sorted((d for d in state.docs.values() if rid in d["rounds"]),
                    key=lambda d: (-d["rounds"][rid], d["key"]))
    articles = ranked[:cfg.get("articles", 16)]
    q = set(terms(state.question))
    probes = [set(terms(x)) for x in state.rounds[-1]["queries"]]

    def salience(span):
        tokens = set(terms(span["text"]))
        direct = len(tokens & q) / max(1, len(q))
        specific = max((len(tokens & p) / max(1, len(p)) for p in probes), default=0)
        signal = bool(re.search(r"\b(results?|conclusions?|findings|increased|decreased|associated|"
                                r"reduced|significant|inhibited|identified|observed|showed|revealed|"
                                r"demonstrated|risk ratio|95% CI)\b", span["text"], re.I))
        return direct + 0.5 * specific + 0.3 * signal

    candidates = []
    for rank, doc in enumerate(articles):
        spans = [sp for sp in harness.spans_of(doc) if sp["view"] != "title" and sp["text"] not in texts
                 and 24 <= len(sp["text"]) <= 1600]
        for i, sp in enumerate(sorted(spans, key=salience, reverse=True)):
            candidates.append((salience(sp) + 0.65 / (1 + rank / 4) - i * 0.09, sp))
    return articles, candidates
