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
