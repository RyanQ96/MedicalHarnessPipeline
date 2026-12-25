# Clinical measure preservation · lane 45448

## Design before implementation

Parent and control are `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`.
A pair starts from two independent copies of the **same exact pre-Writer state**.
Use `full_writer` with `enabled=true`, `order="uses_first"`,
`revision="preserve_explicit"`, `relation_completion=true` and
`outcome_map="off"`. Only the treatment sets `clinical_measure=true`.
No shared write or other treatment. Reject invalid opt-ins before asking.
Leave configuration files and every other experiment alone.

Hypothesis: when results are compressed into prose, giving the Writer a
small index of the source's own measurement words may preserve the meaning
of an estimate. A correct number can still describe the wrong quantity.
Test one intervention at the existing first write only.

* Start with the ordinary single-report projection. For a card U inspect
  only its attached excerpts S. Use the card as a locator, never as evidence.
  Require a uniquely matching local result with the same ordered point
  value(s) and shared endpoint wording. Skip titles, methods, ambiguous
  matches, competing clauses and unsupported formats. Interval limits,
  confidence levels and person-time scales cannot supply the point match.
  Ignore the question, metadata as evidence, other cards, unused spans,
  study maps and any later events.
* Supply a short, optional `measure_checks` index in the **user data**
  keyed by U:S, with only literal measurement cues in source order. No
  synthesized facts, inferred event definitions, calculations or arm
  assignments. Keep the original cards and sources intact. In the same
  request add one fixed instruction to check those words in context only
  for results already being used. Preserve the unit of observation (first
  or recurrent events versus people with any event), statistic (mean,
  median or count), denominator and time basis (person-time versus
  cumulative risk), and each arm's point estimate versus its interval.
  Prohibit borrowing from the question or any other result or report.
  This is a reading aid. Lexical agreement cannot certify entailment.
* Use at most eight addresses, at most 1,024 additional serialized UTF-8
  bytes and at most 30,720 total serialized bytes when injecting. Abstain
  without truncating evidence if over budget or no safe address survives.
  Bytes are a conservative offline screen. The real 32,768-token check
  with the original 2,048-token Writer reserve remains authoritative.
  Disabled and abstaining requests must match the ancestor byte for byte.
* Use the same pure request builder for delivery and offline reconstruction
  by 00. Reconstruct both arms from untouched inputs, compare raw bytes and
  SHA-256 against the write event. Do not use the post-delivery answer.
  No extra calls, schema or output changes, binding edits or later changes.
  Preserve duplicate-ID collapse, relation offer/application, the ordinary
  completion path, static checks, Local and Whole vetoes and fallback.

## Falsification and scope

Use fresh fictional human clinical examples only, in an isolated CPU test
with seccomp, temporary local dependencies and a scripted backend. Contrast
matched and mismatched endpoints, numbers, interval-only matches, unrelated
sources, ambiguous results, different summaries and question-only cues.
Exercise real deliver through export. For identical replies compare all
later wires and delivered citations, including duplicate collapse, both
completion paths and admission failures. Check the entire request envelope,
byte limits and reported usage boundaries.

For a future independent paired evaluation, count abstentions and fallbacks
in the assigned arm. Compare supported endpoint/statistic retention and
losses, wrong-arm transfers, changed estimands and interval errors on each
side, along with admission and coverage. Do not select winners per item.
This implementation task stops at deterministic request and plumbing tests.
No inference, service contact, real data, quality estimate or promotion.
