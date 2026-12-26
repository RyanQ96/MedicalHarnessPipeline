# Optional two-report comparison units

Import `research.observation_store26.comparison_units` explicitly. Nothing registers a
Writer mode or runs a model. Keep one unchanged `payload = full_writer.project(state)[0]`
and the corresponding trusted `roles` and decoded review `value` throughout a request.
The caller supplies roles from the exact checked candidate, for example
`{"U1":{"result":["S2"],"context":["S1"]}}`. Missing roles are fine. Each eligible
card needs a nonempty result list followed by context matching its entire ordered
source path. Title excerpts can provide context only. All original cards remain
available to the Writer.

1. `review(payload, roles)` returns `None` or a triple for `wc.wire("local", *triple)`
   (GPT, 3,072 completion tokens). The reader gets the question, eligible paths and
   their full excerpts. It can return `{"units":[]}` or up to four proposals.
2. `prepare(payload, roles, value)` returns `(triple_or_None, audit)`. Use
   `wc.wire("write", *triple)` for an offer. The only changes are a supplement to
   `wc.WRITE`, a `comparison_units` map and extra IDs in the native uses-first enum.
   At either no-op, leave the original Writer flow alone.
3. `expand(payload, roles, value, draft)` returns `(native_draft, audit)`. Pass
   `native_draft` to `full_writer.expand(payload, native_draft)` before the usual
   checks. A sole `"P1"` in a sentence's `uses` becomes the two original U IDs in
   proposal order. Each contributes its complete original path. Ordinary one- or
   two-U sentences and all text stay intact. A mixed, unknown or repeated ID in
   one sentence or a malformed draft raises `ValueError` for the whole draft.

For the synthetic question “How did sorting time change across warehouses?” one
possible review is

```json
{"units":[{"outcome":"sorting time","left":"U1:S2","right":"U2:S5","comparison":"qualified_contrast"}]}
```

Here both studies might report lower times while only one reports a significant
reduction. `qualified_contrast` concerns each study's own conclusion. `co_direction`
and `discordant_points` concern the directions of aligned point estimates.
`descriptive_only` permits a supported side-by-side description. Different significance
does not establish interaction. `non_comparable`, `skip` and `uncertain` produce no P.

## Guarantees and limits

- The outcome must be a unique, case-sensitive question substring of 1–80 characters
  containing a letter, with no surrounding whitespace or clipped alphanumeric word.
  W1 receives that question slice, a closed label and addresses. A locator cannot
  establish that either excerpt reports this outcome or that the scopes align.
- Each witness must be an offered result on that U. Reports sharing a normalized
  record ID component, nonempty title or eligible result line are conservatively
  blocked. This can exclude real comparisons and cannot detect all overlapping
  studies. Independence is unknown. The Writer must check both observations,
  retain requested distinctions and leave unsafe comparisons out.
- Invalid proposals reject the whole review. Each unordered result S pair and
  each outcome location for an unordered report pair may appear at most once,
  including abstentions. This also blocks reusing one pair of lines for two outcomes.
  The simple schema leaves cross-field constraints to the local checks.
- Each complete wire must satisfy `len(wire) + wc.CAP[tag] + 1024 <= 32768`.
  The original W1 is checked before review and the extended W1 before use.
  Nothing is truncated. This byte guard cannot check actual runtime token usage.
- Audits contain counts and addresses only. Question offsets are zero-based,
  end-exclusive character indices. Selected sentence positions start at one.
  Expansion recomputes the offer. It cannot authenticate upstream roles or detect
  a different snapshot or reply that still admits the same addresses.

Run only the synthetic CPU suite with
`python3 -B -S -m unittest -v research.observation_store26.test_comparison_units`.
