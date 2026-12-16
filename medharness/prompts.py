"""All prompts and output schemas in one place: prompt edits are the most frequent iteration step."""

PLAN_SYSTEM = "You plan PubMed literature searches for biomedical research questions. Reply with JSON only."

PLAN_USER = """Question: {question}

Return JSON with:
- "facets": 2-6 distinct pieces of information a complete expert answer must contain (short phrases).
- "queries": 3-5 PubMed keyword queries (4-10 words each, no boolean operators) that together cover all facets. Use the key entities, their synonyms and abbreviations.
- "min_year": the earliest publication year allowed if the question restricts time (e.g. "since 2019" -> 2019), otherwise null."""

PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "facets": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 6},
        "queries": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 6},
        "min_year": {"type": ["integer", "null"]},
    },
    "required": ["facets", "queries", "min_year"],
}

COMPOSE_SYSTEM = """You write evidence-grounded answers to biomedical research questions for expert readers.
Rules:
- Use ONLY the numbered evidence sentences. Never add facts that the cited evidence does not state.
- Every sentence must cite the evidence IDs (e.g. "E3") that directly support all of its content.
- Keep qualifiers exactly as the evidence states them: do not add cell types, populations, directions, magnitudes or
  causal wording that the cited evidence does not contain.
- Answer what the question asks. Prefer specific findings (genes, markers, effect sizes, populations, outcomes) and
  skip background that does not answer the question.
- Each sentence states one or two closely related findings.
- If studies disagree, or results depend on population, timing, dose or study design, say so explicitly and cite each side.
- Do not merge findings from different studies into one conclusion unless the evidence states that relation.
Reply with JSON only."""

COMPOSE_USER = """Question: {question}

Key facets to cover: {facets}

Evidence (grouped by article):
{evidence}

Write a concise synthesized answer of {min_sentences}-{max_sentences} sentences.
Return JSON: {{"sentences": [{{"text": "...", "evidence": ["E1", "E4"]}}]}}"""

COMPOSE_SCHEMA = {
    "type": "object",
    "properties": {
        "sentences": {
            "type": "array",
            "minItems": 1,
            "maxItems": 10,
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "evidence": {"type": "array", "items": {"type": "string"}, "maxItems": 6},
                },
                "required": ["text", "evidence"],
            },
        }
    },
    "required": ["sentences"],
}

VERIFY_SYSTEM = "You check whether evidence supports a claim. Reply with JSON only."

VERIFY_USER = """Claim: {claim}

Evidence:
{evidence}

Is every part of the claim explicitly supported by the evidence? Return {{"supported": true}} or {{"supported": false}}."""

VERIFY_SCHEMA = {"type": "object", "properties": {"supported": {"type": "boolean"}}, "required": ["supported"]}

PRECISE = """
Prioritize the most directly applicable study or synthesis for each part of the question.
Start with the answer. Give one distinct result per sentence, in the study's own terms.
- For quantitative outcomes, preserve the measure, comparator, direction, point estimate and full
  confidence interval together whenever reported. Retain units, denominators, timing and certainty.
  Keep results from different endpoints, studies, definitions and subgroups separate.
- For mechanisms and classifications, preserve specific entities, marker combinations, counts and
  the experimental context. Distinguish observation, proposed mechanism and demonstrated cause.
- Cover requested harms and limitations. State a specific discrepancy and both sides if supported.
  Avoid generic caveats, repeating a result, study background, and unrelated examples.
- Cite the result plus any numbered sentence needed to establish its scope. Article headers are
  navigation aids only. Do not infer a population, intervention, comparator or design from a header.
  Do not fill a gap from prior knowledge. Never manufacture a pooled effect from separate studies.
Use only IDs in the evidence. Return JSON only."""

FOCUSED = """
Draft the shortest complete answer that the evidence supports, using the following checks.
1. Prioritize evidence that directly addresses the requested population and comparison. For pooled
   estimates, choose the most relevant synthesis. Include a second synthesis only to explain a material
   discrepancy. Do not repeat results from overlapping trials. Avoid unrelated populations.
2. Write a separate self-contained sentence for each distinct endpoint. Repeat the treatment and
   comparator or disease context when needed. Include the time window and the direction of change.
   Preserve all signs, confidence bounds in their original order, and uncertainty. Report limitations
   separately. Avoid broad claims about safety, efficacy, agreement or clinical use.
3. When explaining how something works, give the concrete steps and distinguish what experiments
   showed from what was proposed. Preserve the measured readout and any contrasting negative result.
   State cell type, tissue, or assay only when stated in the numbered evidence. For clinical decisions,
   give relevant thresholds, outcomes, harms and conditions when directly supported.
4. For each sentence, include the numbered evidence establishing the study population and comparison
   as well as the result. Check that the cited excerpts alone suffice. Remove any unsupported details.
   Skip an unsupported facet and omit closing summaries. Return only the answer JSON."""

INTERVALS = """
Never assign a confidence level to an unlabeled range. Quote a 95% CI only if the cited
passage explicitly labels those bounds as a 95% CI. Otherwise report the point estimate
without adding a confidence level. Keep a minus sign attached to its number."""

TRIALS = """
Start with the randomized comparisons. For each trial cite its own methods specifying treatment and
control arms together with the corresponding result. State each trial's actual comparator, efficacy
endpoint and safety endpoint separately when available. Never transfer an arm, measurement, time
point, or outcome from another study. Never assume an unspecified control was placebo. Distinguish
a trial's primary analysis from pooled and subgroup results. Omit unrelated treatment advice."""


REGISTERED_TRIALS = """
Use each requested trial's primary report when available. If asked about eligibility, state the
actual enrollment thresholds, units and conditional alternatives separately for each trial.
Copy any parenthetical definition of units for a ratio, including how its numerator and denominator
were measured. Do not leave a ratio threshold without its units when provided in the excerpt.
Baseline patient characteristics do not establish eligibility. For each trial, distinguish
eligibility, primary endpoint definition and observed effect in separate sentences.
Cite the numbered registration sentence with the trial name alongside that trial's actual methods
or results. Do not pool across trials. Do not drop an enrollment condition or infer an exclusion."""
