# J1 — one optional verbatim locator per already cited report

Frozen before implementation on 6b5c4c1033c2378a0538d5bef91f7c047e24b73f.
The hypothesis is that a small piece of missing *locating context* can be exposed at the
article level without changing either the scientific pipeline or the claim-level evidence.
The intervention is an export projection. It cannot certify or repair a claim.

## Fixed decisions

* Start with export.render. The only writable field is the matching ref_excerpt, by literal
  suffix addition. At most one per reference, possibly several references per answer.
  Use exactly five characters ` ... ` and one full sentence of at most 415 Unicode code points.
  No clipping. docs/rules.md:116–129 describes the verbatim join and leaves the official
  maximum unresolved. This cap is an experiment limit. Stop if stricter rules are established.
* Consider only a rendered sentence that cites just this report. Its own abstract citation
  must be traceable to the same key and original line. Mixed-report sentences contribute no
  positive signal. Never use the question, plan, other articles, model decisions, titles,
  author names or other sentences' link union to supply facts. Use the rendered bibliography
  and old excerpt only to exclude information already exposed. Do not score other papers.
* Only that document's existing abstract is eligible. Split with the original corpus.sentences,
  preserving original indices as in pipeline.spans_of. Require a complete, unique, unmodified
  natural sentence, exact half-open character offsets, and agreement with the original State
  address if already present. Never combine lines, insert titles or use full text as new context.
* Require an explicit local description of the current study, population, intervention or
  endpoint in a design/definition sentence. Exclude historical discussion, other studies,
  unresolved attribution, subgroup or extension, negation, disclosure, conflict and competing
  result signals. Do not infer a role from statistical values or proximity.
* Require an exact word-bounded identity phrase in that answer sentence and the new line.
  It must contain a distinguishing term absent from both the old excerpt and bibliography.
  Use a multi-content-word phrase or a distinctively marked name. Names must retain their
  spelling. No stemming, alias lookup, unit conversion or numeric matching as positive signals.
  Require a second, distinct non-generic lexical anchor in the new line, the same claim and
  its own already cited abstract evidence. Unexplained additional qualifiers are a veto.
  Generic language, numbers, publication years and labels alone cannot trigger anything.
* Multiple plausible source lines, including competing interpretations, mean abstention.
  No ranking or tie-breaking by results, no second choice when the unique line is blocked.
  A deterministic phrase within the same line is only an audit address. No report is required
  to trigger and an empty set of changes is a valid outcome.

## Falsification and limits

Use only original fictional warehouse records. Require exact baseline parity except the
permitted suffix, stable links, numbering, book entries, ordered keys and all source fields.
Test identity, population, intervention and endpoint examples, unrelated names, mistaken
populations, subgroups, disclosures, conflict, missing provenance, two plausible lines,
repeated text, different reports, no new signal and both length boundaries.
Document reach limits and ambiguous examples. Literal agreement cannot establish an analysis,
entailment, study independence or a causal claim. If a qualifier or scope is unclear, abstain.
No model, retrieval, other branch, runtime hook, external input or real score is part of J1.
