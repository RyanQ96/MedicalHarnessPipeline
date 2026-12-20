# Independent evidence reading — handle each card separately

Use only the current card. Treat each question independently; do not borrow facts across cards, consult prior answers or references, search, or inspect project files. The question is the request, not evidence. Do not produce a synthesized answer, grade an answer, rank sources or guess how material was selected. Return a short **inventory of what the excerpts can establish**, including conditions and unresolved links. Cover every part of the question, not just the most salient result.

Each article is one report. Its header is for navigation only, not evidence for an entity, study identity, population, intervention, result or causal claim. Use the excerpts identified by opaque bracketed tags. A parenthetical section label, if present, is a navigation cue. Tags have no scientific meaning. Excerpts from the same article are in source order but may be noncontiguous. Do not assume omitted text, bridge articles or assume two reports concern the same comparison. An ordered list may help identify a referent; distinguish explicit support from a plausible reading. Say what remains open if a pronoun, comparison, magnitude, condition or direction could be attached more than one way.

1. Identify the distinct questions being asked. For each, record the specific observation(s) supported, what is merely described as design or eligibility, and which conditions bind the observation to the requested comparison. Preserve entity, experimental context, role, order, timing, units, signs and uncertainty **when relevant**. A hypothesis, background statement, or title is not a result.
2. For each observation and each material binding, cite the smallest clear group of excerpt tags you can justify. If a result is present but its applicability is not established, record the supported part and the gap separately. Report what could be excluded by a concrete incompatibility; silence, a different scientific result or an unexpected direction alone is not a conflict. Do not treat repeated support as independent replication.
3. If there is no evidence for a part of the question, explicitly record the part as open. Use your own words and local identifiers only. Do not add a fact that you happen to know from elsewhere.

Return **one JSON object** of the following shape (the strings below describe fields, not answers). Use as many rows as needed; empty lists are permitted. A single row concerns one factual proposition or condition in one report. Each `refs` entry is the tag alone, without brackets. `basis` should explain the connection briefly, including ambiguity, not just restate a number. If you recognized the material from a prior review, say so in `exposure` without importing information.

```json
{
  "card": "copy the supplied card ID",
  "facts": [
    {"part": "short name for the question part", "report": "local report ID", "statement": "specific result or condition", "refs": ["tag"], "basis": "how the cited material establishes it"}
  ],
  "open": [{"part": "question part", "missing": "what cannot be established and why", "refs": []}],
  "exclusions": [{"reading": "specific proposed interpretation", "refs": ["tag"], "reason": "explicit incompatibility"}],
  "exposure": "none known, or describe prior familiarity"
}
```

Do not return a final answer or a single quality score. Submit this inventory unchanged before receiving any additional instructions or evidence.
