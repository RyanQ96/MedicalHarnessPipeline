# S63 · Study Map observation ledger

Use `research.observation_store26.sibling_ledger.project(events, spans, candidates)`
at the boundary **before the first scope review**. This is an offline, read-only
projection. It makes no requests, selects nothing and changes no runtime defaults.

## Inputs

Pass one question's original ordered event list, ending before `scope_review`.
Keep positions intact, including stage-only placeholders for ignored stages.
Project each relevant event to exactly these fields.

| Stage | Fields besides stage and key |
| --- | --- |
| study_map | sources, error, name, edges, registrations, findings |
| study_check | candidate_id, candidate, result_ids, flags, error, accepted, repair |
| report_check | candidate, result_ids, context_ids, flags, error, accepted |

Use native findings with text, result, context and optional bindings. Supply
`spans[id]` with id, key, view and text, and the raw scope candidate dictionary
(`C1`, `C2`, …) **before filtering**. Both candidate types contain just text and
ordered spans. Use plain JSON types and native IDs. The caller owns prefix
completeness, question conditioning, source authenticity and snapshot alignment.
Known review and later stages are rejected. Unrelated stages are ignored.

A failure returns only `ok=False`, a reason code and the zero-based event index
(or null for input errors). Invalid links, inconsistent acceptances, unknown
originals and malformed rows invalidate the projection. A recorded check error
is an outcome. An errored map must have no findings and still occupies a slot.

## Identity and audit

* Selection means an observed original study check. P report and finding numbers
  are one-based in map encounter order. U uses the key and zero-based finding
  number. Its sparse report slot is preserved verbatim and cannot be verified
  from this input. A report check may precede its map. Original study checks
  require a preceding map.
* Native `study_binding.witness` resolves graph paths, including attached identity.
  The ledger compares key, unchanged text, ordered result IDs and ordered resolved
  context IDs. Identical proposals share one observation in first-check order.
  Joins use literal strings. Output substitutes UTF-8 SHA-256 for prose.
  Projected flags and acceptance are recorded facts. There is no verifier replay
  or inference about optional checks absent from the projection.
* On success, read `observations`, `checks`, `candidates` and `counts`. All
  output indices are zero-based. Look up event index `n` as `checks[str(n)]`.
  Each observation lists map event, finding indices, aliases, initial checks and
  retries. Checks retain outcomes, paths, exact raw IDs and retry parent where
  applicable. A repair requires a prior rejected or flagged parent, the same key
  and a subset of its results, with one retry per parent. L identifies a report
  parent by original event index and can never select a graph finding.
* `other_findings` counts each other graph row sharing any result ID once,
  including unselected rows. Each entry gives its index, shared IDs, initial
  checks and exact acceptance and raw links. These joins do not establish which
  route produced a raw candidate.

## Reading the two statuses

`acceptance_status == "other_result_only"` isolates observations without an
exact acceptance where some other accepted check uses at least one result.
`exact` includes matching report checks, originals or repairs. `none` means
neither kind was observed. Inspect `addresses[sid]` for individual result and
context uses, especially with partial overlap across multi-line results.

`raw_status` is independently `exact` (same text and ordered flattened path),
`other_citation_only` or `none`. Raw rows have no result/context split.
`raw_citing_ids` includes **every** citation of any result address.
`cited_without_exact_acceptance` counts observations with such a citation and
no exact acceptance, even if a raw row matches exactly. Follow a candidate's
`accepted_checks` to inspect all exact text/path witnesses. Per-address
`raw_roles` reports result or context when those witnesses agree, ambiguous for
conflicting roles, unknown without witnesses, and mixed for cross-report rows.

For single-line results, `numbers` lists simple decimal tokens in the proposal
and all matching source ranges. Offsets are half-open Unicode character indices
within each original string. Decimal point and interpunct, redundant zeros and
minus glyphs normalize without rounding. Explicit signs and percent markers
remain distinct. Repetition exposes multiple locations with no choice between
them. Grouped numbers, ranges, exponents, units and scope attribution are outside
this diagnostic. No numeric match affects a join. Neither status determines
semantic coverage, equivalence, omission or eligibility for later review.
