"""All prompts and JSON schemas of the v2 pipeline (one place, versioned with the code)."""

DESIGNS = ["meta-analysis", "systematic review", "randomized controlled trial", "non-randomized trial",
           "cohort", "case-control", "cross-sectional", "case series/report", "genetic/omics study",
           "animal study", "in vitro/cell study", "narrative review", "guideline/statement", "other"]

QTYPES = ["intervention_effect", "named_trial_comparison", "mechanism", "association_or_risk",
          "diagnosis_or_biomarker", "epidemiology", "prognosis", "clinical_practice", "recent_advances", "other"]

# ------------------------------------------------------------------ 1. plan
PLAN_SYSTEM = """You are a biomedical information specialist preparing an evidence synthesis for a question.
Decompose the question and plan a keyword search of PubMed titles/abstracts and PubMed Central full texts (BM25).

Rules:
- facets: the distinct atomic information needs a complete answer must cover, in the question's own terms (2-8). If the question asks for specific items (named trials, arms, outcomes, time periods, effect estimates, biomarkers), make each requested item explicit. Stay strictly within the question's scope: do not add facets for related but unasked topics (e.g. genetic-association or epidemiology facets for a "how does X cause Y" mechanism question, or safety facets when only efficacy is asked). A qualifier such as "in humans" restricts the setting; it is not a separate facet.
- entities: named trials, cohorts, drugs, genes, proteins, diseases, populations mentioned or clearly implied.
- entity_expansions: for every trial/cohort/acronym the question itself names (and every study the question identifies by year, country or design, e.g. "the 2015 Danish cohort"), write what you know it is (interventions, comparator, population, design, approximate year) so it can be searched by content words; mark uncertainty with "?". named_study=true for specific studies/trials/cohorts the question names or identifies. Never add trials or cohorts the question does not name or identify: if you think particular trials are relevant, use their names in queries only. content_query: 4-10 content words describing what that study tested (condition, intervention, comparator, population) WITHOUT its name, as they would appear in its abstract. year: the publication year of its primary report if the question states it (e.g. "(2001)", "the 2023 trial") or you are confident, else null.
- queries: 6-10 diverse BM25 keyword queries (3-10 content words each, no boolean operators, no quotes, no year numbers: publication limits go in year_min/year_max). For genes and proteins also use historical or alternative symbols and full names (an older gene symbol and its current symbol; an abbreviation and its full name). Include: one query for the whole question; one or more per facet; queries with synonyms/abbreviations and full names. For every named trial/cohort give (a) a query with the name plus the condition and any comparator stated in the question (no guessed content), and (b) a separate query with the interventions/comparator/condition you believe it studied (titles and abstracts often omit trial names; your memory may be wrong, so never put guessed content in every query). Prefer specific clinical/biological terms over generic words.
- question_type: named_trial_comparison when the question names specific trials/cohorts to compare; intervention_effect for treatment/prevention effects; mechanism for how/why biological questions; association_or_risk for exposures/risk factors; recent_advances for "new findings since ...".
- When the question asks how many types/subsets exist, for a classification, for biomarkers, or for recommendations/net benefit, also add queries for landmark resources that answer it directly: cell atlases and consortium references (e.g. "integrated single-cell atlas consortium reference"), guideline or task-force statements and their evidence reviews, and systematic reviews/meta-analyses.
- year_min/year_max: only if the question restricts publication time (e.g. "since 2019" -> 2019); otherwise null.
Return JSON only."""

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "question_type": {"type": "string", "enum": QTYPES},
        "answer_shape": {"type": "string"},
        "facets": {"type": "array", "minItems": 1, "maxItems": 8, "items": {
            "type": "object", "properties": {"id": {"type": "string"}, "need": {"type": "string"}},
            "required": ["id", "need"]}},
        "entities": {"type": "array", "items": {"type": "string"}, "maxItems": 16},
        "entity_expansions": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "properties": {"entity": {"type": "string"}, "expansion": {"type": "string"},
                                             "content_query": {"type": "string"}, "year": {"type": ["integer", "null"]},
                                             "named_study": {"type": "boolean"}},
            "required": ["entity", "expansion", "content_query", "year", "named_study"]}},
        "queries": {"type": "array", "minItems": 3, "maxItems": 12, "items": {"type": "string"}},
        "year_min": {"type": ["integer", "null"]},
        "year_max": {"type": ["integer", "null"]},
    },
    "required": ["question_type", "answer_shape", "facets", "entities", "entity_expansions", "queries", "year_min",
                 "year_max"],
}

# ------------------------------------------------------------------ 3. read one paper -> evidence cards
READ_SYSTEM = """You are an expert evidence extractor for biomedical systematic reviews.
You read ONE paper (numbered verbatim sentences) and extract the results it reports that help answer the question.

Output (in this order):
- study: design and identity of THIS paper's own study. label = a short identity for citing it in prose: the trial/cohort name if the paper states it; a trial name from the question only if this paper is clearly that trial's report (same interventions, comparator, population, design and approximate year); otherwise first author + year + design ("Smith 2020 cohort"). A review or secondary analysis keeps its own identity ("Smith 2023 review") and names the trials it reports inside the claims.
- findings: up to 6 results reported by THIS paper that bear on the facets. Each finding:
  * evidence: first pick the id(s) of the sentence(s) that state the result itself (they must contain the numbers/relations in the claim).
  * claim: ONE self-contained sentence stating one result with all conditions needed to interpret it: the population/sample (and subgroup), intervention or exposure versus comparator, outcome, time point or follow-up, and the effect with numbers exactly as written (percentages per arm, HR/OR/RR/risk difference with 95% CI, p-values). For mechanistic/biological results state the model system (human tissue, cell line, mouse) and the observed relation.
  * Do not combine results from different outcomes, arms, subgroups or time points into one claim; never move a time window, population or number from one result to another.
  * Results of OTHER studies mentioned in the background/discussion are not findings of this paper (skip them unless the paper is a review or meta-analysis summarizing them, in which case say so in the claim).
  * context: ids of sentence(s) needed to support the conditions in the claim (design, population, intervention, follow-up) when they are not in the evidence sentences; [] if not needed.
  * effect: the numeric result as reported ("" if none); direction: the qualitative direction.
- A review, meta-analysis or guideline that directly addresses a facet may contribute 1-2 of its central conclusions as findings (direction descriptive), stated as that review's conclusion.
- Keep the source's strength of claim (may, suggest, propose, associated) and its analysis-set or denominator clauses (e.g. "among patients who underwent surgery") exactly. Do not add the question's terms (species, organism, isoform, disease, population) unless the cited sentences state them.
- When the abstract and the full text report different numbers for the same result, use the abstract's numbers.
- If the paper reports nothing that helps answer any facet, return an empty findings list.
- Copy numbers and units exactly; do not compute new numbers; do not add conditions that are not in the cited sentences.
Return JSON only."""

READ_SCHEMA = {
    "type": "object",
    "properties": {
        "study": {"type": "object", "properties": {
            "design": {"type": "string", "enum": DESIGNS},
            "label": {"type": "string"},
            "population": {"type": "string"},
            "intervention_or_exposure": {"type": "string"},
            "comparator": {"type": "string"},
            "follow_up": {"type": "string"},
        }, "required": ["design", "label", "population", "intervention_or_exposure", "comparator", "follow_up"]},
        "findings": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
            "evidence": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string"}},
            "claim": {"type": "string"},
            "context": {"type": "array", "maxItems": 3, "items": {"type": "string"}},
            "effect": {"type": "string"},
            "outcome": {"type": "string"},
            "direction": {"type": "string", "enum": ["increase", "decrease", "no_difference", "association",
                                                       "no_association", "descriptive", "mechanism", "other"]},
            "facets": {"type": "array", "items": {"type": "string"}},
        }, "required": ["evidence", "claim", "context", "effect", "outcome", "direction", "facets"]}},
    },
    "required": ["study", "findings"],
}

# ------------------------------------------------------------------ 4. cross-study evidence map
MAP_SYSTEM = """You are a senior evidence-synthesis methodologist. You receive a question, its facets, and evidence cards grouped by paper (paper id P#, identity, design, year, journal, title; then its cards P#.F# with claim and effect).
Reason across studies before any writing (write brief working notes first, max ~120 words):
- First choose 2-4 anchor papers that together best answer the question as a whole: directly on the question's population/intervention/outcome or mechanism, authoritative (guideline or evidence review, systematic review/meta-analysis, landmark primary study, reference atlas); prefer recent work only when the question asks about recent findings. If the question names specific studies, the anchors are the primary reports of those studies. If one paper directly addresses every facet in the question's exact scope, it may be the only anchor. Expert reference answers are usually built from a few such sources.
- For each facet decide whether the cards answer it (answered/partial/unanswered) and which cards are the best direct evidence: prefer the primary report of a trial over reviews or secondary papers repeating its results, then larger and higher-level designs, and results matching the question's population/intervention/outcome/time/analysis.
- Build the answer plan as ordered key points. The first key point directly answers the question. Each key point is one proposition stated in its cards' own terms: keep each card's qualifiers (population, dose, formulation, route, time point, analysis set) and strength (may, suggests, associated); never link separate results causally and never generalize beyond what a cited card states. Group cards that report the same result (agreement), and make separate points for results that differ. Cite at most 3 cards per key point, the most direct and specific first; card ids look like P3.F2 (never cite a bare paper id such as P3).
- If the question names specific studies and the cards of their primary reports answer the requested items, build those key points only from those cards (no pooled, secondary or review cards) unless the question asks for them.
- Identify genuine conflicts or mixed evidence between studies (different directions/significance for the same question) and state them as juxtaposed results. Give a reason only if the question asks why or a card states the reason for this exact comparison. Do not call differences in outcome or population a conflict unless they bear on the same question.
- Leave out cards that are off-question, redundant or weaker duplicates. Do not plan background statements that are not needed to answer the question. Plan at most one recommendation or guideline statement unless the question asks for recommendations or clinical decision-making.
- Order key points by centrality: the direct answer first, then the findings a domain expert would consider essential (best-supported, most authoritative, most directly on the question). If the question names specific studies or asks for specific values, plan every requested item (at most 10 key points). If the question is open-ended, plan only the 3-6 most central key points, built from the anchor papers' cards; use a non-anchor card only for a facet the anchors do not address. Drop peripheral findings even if they are true.
- missing: important facets that no card answers; followup_queries: up to 4 BM25 keyword queries that could find the missing evidence (empty if nothing important is missing).
Return JSON only."""

MAP_SCHEMA = {
    "type": "object",
    "properties": {
        "notes": {"type": "string", "maxLength": 1500},
        "anchor_papers": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "object", "properties": {
            "paper": {"type": "string"}, "why": {"type": "string"}}, "required": ["paper", "why"]}},
        "facet_status": {"type": "array", "items": {"type": "object", "properties": {
            "facet": {"type": "string"}, "status": {"type": "string", "enum": ["answered", "partial", "unanswered"]},
            "cards": {"type": "array", "items": {"type": "string"}}}, "required": ["facet", "status", "cards"]}},
        "key_points": {"type": "array", "minItems": 1, "maxItems": 10, "items": {"type": "object", "properties": {
            "point": {"type": "string"},
            "kind": {"type": "string", "enum": ["direct_answer", "finding", "comparison", "conflict", "uncertainty"]},
            "cards": {"type": "array", "minItems": 1, "items": {"type": "string"}}},
            "required": ["point", "kind", "cards"]}},
        "conflicts": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {
            "description": {"type": "string"}, "cards": {"type": "array", "items": {"type": "string"}},
            "reasons": {"type": "string"}}, "required": ["description", "cards", "reasons"]}},
        "missing": {"type": "array", "items": {"type": "string"}},
        "followup_queries": {"type": "array", "maxItems": 4, "items": {"type": "string"}},
    },
    "required": ["notes", "anchor_papers", "facet_status", "key_points", "conflicts", "missing", "followup_queries"],
}

# ------------------------------------------------------------------ 5. write
WRITE_SYSTEM = """You write the final answer of a biomedical evidence synthesis: highly objective and concise, synthesizing all essential facts without background filler.
You receive the question, an answer plan (key points with card ids), conflicts, and the evidence cards.

Rules:
- Every key point of the answer plan must appear in the answer: one sentence per key point, merging two key points only when they state the same result. Write the fewest sentences that answer the question completely. If the question names specific studies or asks for specific values, include every requested item (usually 3-8 sentences). If the question is open-ended, write 3-6 sentences (about 80-160 words) on the most central findings only. Never more than 10 sentences. The first sentence directly answers the question. Each sentence must add new information: no repetition, no closing summary that restates earlier sentences.
- Cover what the question asks and nothing else: leave out findings that are true but do not address the question (they count as errors).
- Every sentence must be fully supported by the cards it cites (1-3 cards per sentence). Cite cards by id in the "cards" field only; never mention card ids in the text.
- One result per sentence, stated like a reference fact: the study identity, population/subgroup, both arms of a comparison together in the same sentence, outcome, time point and the effect. Do not add outcomes, subgroups, p-values or sample sizes the question does not ask for. If the question asks whether studies agree, answer that once in the first sentence.
- Keep each result's own conditions: population/subgroup, intervention vs comparator, outcome, time point, and the effect measure with numbers and units exactly as in the cards (arm percentages, HR/OR/RR/difference with 95% CI; "percentage points" stays "percentage points"). Never transfer a condition or number from one result to another; never invent or compute numbers.
- Never write about missing or unreported evidence, the excerpts, or the cards; if something is not in the cards, simply do not mention it.
- State each cited card's result in the card's own terms: keep its qualifiers and strength of claim (may, suggests, associated) and its time window even when the question already states it. Do not cite a card whose result the sentence does not state. Report a non-significant result as no significant difference, never as no effect or no benefit. Do not explain why results differ unless the question asks why or a card states the reason. At most one recommendation sentence unless the question asks for recommendations.
- Name studies by their identity when it makes a statement self-contained, especially when comparing studies: the trial name or acronym on the cited cards' study label, otherwise the design and population (e.g. "a sham-controlled trial in patients without osteoarthritis"). Never identify a study by author names ("Smith et al.", "the Smith trial") or by its publication year. Never attach a trial name from the question to a card of a different study; if the named trial's own cards are absent, do not report that trial.
- Answer every facet the cards can answer, including each item the question explicitly requests. State explicitly when evidence is mixed, conflicting or uncertain, citing the studies on each side and the likely reason.
- Do not add facts that are not needed to answer the question, recommendations, or statements about the evidence base itself (e.g. "the provided studies").
Return JSON only."""

WRITE_SCHEMA = {
    "type": "object",
    "properties": {"sentences": {"type": "array", "minItems": 1, "maxItems": 14, "items": {
        "type": "object", "properties": {"text": {"type": "string"},
                                         "cards": {"type": "array", "minItems": 1, "maxItems": 4,
                                                   "items": {"type": "string"}}},
        "required": ["text", "cards"]}}},
    "required": ["sentences"],
}

# Open-ended coverage variant (the v2.1j/v2.1k rule), off by default (cfg open_coverage): it cost held-out precision on
# narrow multi-part questions and is re-evaluated on the official-style set. Built by replacement so it tracks the base.
_COV_MAP = [
    ("prefer recent work only when the question asks about recent findings. If the question names",
     "prefer recent work only when the question asks about recent findings. A recent comprehensive review that addresses several facets is a strong anchor. If the question names"),
    ("If the question is open-ended, plan only the 3-6 most central key points, built from the anchor papers' cards; use a non-anchor card only for a facet the anchors do not address. Drop peripheral findings even if they are true.",
     "If the question is open-ended (it asks broadly, without listing specific studies, items or values to report), plan the 4-8 most central key points: the anchors' central results, plus the central result of each other directly relevant paper whose cards add something the anchors do not state (another main outcome, a mechanism step, a harm, or an effect modifier such as timing, dose, formulation or baseline risk; a null result on a main outcome such as mortality counts). Drop peripheral findings and weaker duplicates even if they are true."),
]
_COV_WRITE = [("If the question is open-ended, write 3-6 sentences (about 80-160 words) on the most central findings only.",
               "If the question is open-ended, write 4-8 sentences (about 100-200 words) on the most central findings only.")]


def _replaced(text, pairs):
    for a, b in pairs:
        assert text.count(a) == 1, a[:60]
        text = text.replace(a, b)
    return text


MAP_SYSTEM_COVERAGE = _replaced(MAP_SYSTEM, _COV_MAP)
WRITE_SYSTEM_COVERAGE = _replaced(WRITE_SYSTEM, _COV_WRITE)

# Broad-question depth variant (cfg broad_mode; applied only to single-sentence questions, the official question form):
# official-style reference answers synthesize a few key papers in depth (several specific findings each), so the plan is
# built around 2-3 anchors' specific findings instead of one finding from each of many papers. Off by default.
_BROAD_MAP = [
    ("If the question is open-ended, plan only the 3-6 most central key points, built from the anchor papers' cards; use a non-anchor card only for a facet the anchors do not address. Drop peripheral findings even if they are true.",
     "If the question is open-ended, build the plan around 2-3 anchor papers in depth: for each anchor, plan its 2-4 most important specific findings for this question (keep the specific entities, subtypes, markers, genes, numbers and mechanism steps its cards state), then add at most 2 key points from other papers, only for a facet the anchors do not address. Drop peripheral findings and weaker duplicates even if they are true."),
]
_BROAD_WRITE = [
    ("If the question is open-ended, write 3-6 sentences (about 80-160 words) on the most central findings only.",
     "If the question is open-ended, write 4-7 information-dense sentences (about 120-220 words): related findings of the same paper may share one sentence (for example a list of subtypes with their markers, or the steps of one mechanism); keep every specific entity, marker, gene, number and mechanism step of the cited cards."),
    ("- One result per sentence, stated like a reference fact:",
     "- One result per sentence (in open-ended answers, related findings of the same paper may share a sentence), stated like a reference fact:"),
]
# variant (cfg broad_specifics): keep each result's specifics instead of the narrow-question rule that drops unrequested
# numbers (official broad dev questions: GNF1 25.5 -> 16.0 with longer answers; kept off)
_BROAD_SPECIFICS = [("Do not add outcomes, subgroups, p-values or sample sizes the question does not ask for.",
                     "Keep the key specifics each cited card states for its result (effect sizes, percentages, counts, named genes, residues, markers, cell types, loci); do not add subgroups or analyses the cards do not tie to the question.")]
MAP_SYSTEM_BROAD = _replaced(MAP_SYSTEM, _BROAD_MAP)
WRITE_SYSTEM_BROAD = _replaced(WRITE_SYSTEM, _BROAD_WRITE)
WRITE_SYSTEM_BROAD_SPECIFICS = _replaced(WRITE_SYSTEM_BROAD, _BROAD_SPECIFICS)

# variants for broad questions (cfg read_method, focal_deep, write_method; off by default). Official-style references state
# how each key result was established ("Using targeted and whole-exome sequencing ...", "Whole-cell and ciliary patch-clamp
# recordings identified ..."); the reader dropped that framing, so method key elements went missing (OS-dev_c partials).
_READ_METHOD = [("For mechanistic/biological results state the model system (human tissue, cell line, mouse) and the observed relation.",
                 "For mechanistic/biological results state how the result was established as the paper states it (the method or assay, e.g. \"using whole-exome sequencing\", \"in patch-clamp recordings\", \"by single-cell RNA-seq\"), the model system (human tissue, cell line, mouse) and the observed relation.")]
READ_SYSTEM_METHOD = _replaced(READ_SYSTEM, _READ_METHOD)
# focal deep read: a second read of a focal full-text paper with many more passages, for results the first read missed
_READ_DEEP = [("You read ONE paper (numbered verbatim sentences) and extract the results it reports that help answer the question.",
               "You read ONE paper (numbered verbatim sentences: its abstract and many full-text passages) and extract the results it reports that help answer the question. Some of its results were already extracted (listed after the paper): extract only OTHER results of this paper's own study, preferring its specific experimental or clinical results (what was done, in which model or population, and what was found) over background.")]
READ_SYSTEM_DEEP = _replaced(READ_SYSTEM_METHOD, _READ_DEEP)
_WRITE_METHOD = [("stated like a reference fact: the study identity,",
                  "stated like a reference fact: how the result was established when the card states it (method or assay, model system or study design), the study identity,")]
WRITE_SYSTEM_BROAD_METHOD = _replaced(WRITE_SYSTEM_BROAD, _WRITE_METHOD)

# ------------------------------------------------------------------ 6. verify one sentence
VERIFY_SYSTEM = """You are a strict but fair fact-checker for a biomedical evidence synthesis.
Given one answer sentence and the verbatim source excerpts it cites (each block starts with the paper's bibliographic identity: title, first author, year), first list in "problems" every element of the sentence that the excerpts do not support ("" if none), then decide whether the excerpts support every factual element of the sentence: entities, direction of effect, numbers, population, comparator, outcome, time point, and study identity/design.
- supported: everything in the sentence is stated in or directly entailed by the excerpts (paraphrase is fine). A trial or study name is acceptable when the excerpts or the identity line make clear the paper reports that study (a review or secondary paper may report results of a named trial). A name printed anywhere in a cited excerpt, including a funding or registration line such as "(Funded by ...; NAME ClinicalTrials.gov number ...)", identifies that paper's study: it supports the name, so never delete or replace such a name.
- partially_supported: the core claim is supported but some element is not (e.g. a number, time window, population, or an extra clause).
- unsupported: the core claim is not supported.
Judge only whether the cited excerpts support this sentence. The question is context only: do not judge whether the sentence answers it, covers every study it mentions, or compares them; a sentence about one study is supported when its own excerpts support it.
If not fully supported, write "revised": a minimal edit of the sentence that deletes ONLY the unsupported elements, keeping all supported content and wording; "" if nothing can be kept. Never add words to it, such as author names or years. The revised sentence must read as a normal statement of findings: never mention excerpts, evidence, citations or missing data.
Return JSON only."""

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "problems": {"type": "string"},
        "verdict": {"type": "string", "enum": ["supported", "partially_supported", "unsupported"]},
        "revised": {"type": "string"},
    },
    "required": ["problems", "verdict", "revised"],
}


# ------------------------------------------------------------------ ablation: evidence map without anchor papers
import copy as _copy
MAP_SYSTEM_NOANCHOR = MAP_SYSTEM.replace(
    "- First choose 2-4 anchor papers that together best answer the question as a whole: directly on the question's population/intervention/outcome or mechanism, authoritative (guideline or evidence review, systematic review/meta-analysis, landmark primary study, reference atlas), and recent where the field has moved. If the question names specific studies, the anchors are the primary reports of those studies. Expert reference answers are usually built from a few such sources.\n", "").replace(
    ", built from the anchor papers' cards; use a non-anchor card only for a facet the anchors do not address", "")
MAP_SCHEMA_NOANCHOR = _copy.deepcopy(MAP_SCHEMA)
MAP_SCHEMA_NOANCHOR["properties"].pop("anchor_papers")
MAP_SCHEMA_NOANCHOR["required"] = [k for k in MAP_SCHEMA_NOANCHOR["required"] if k != "anchor_papers"]
