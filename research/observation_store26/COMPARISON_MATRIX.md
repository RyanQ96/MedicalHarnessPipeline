# S47 · Optional two-result comparison matrix

Use `research.observation_store26.comparison_matrix` explicitly before W1. Nothing
registers it as a default. The module performs no I/O. Keep the original projected
payload, exact role map and decoded review together for the same question throughout
the call sequence. Replay regenerates the addresses from those inputs.

## Coordinator interface

| Call | Result |
| --- | --- |
| `review(payload, roles)` | `None` or a triple for `wc.wire("local", *triple)` |
| `prepare(payload, roles, value)` | `(None, audit)` or `(triple, audit)` for `wc.wire("write", *triple)` |
| `expand(payload, roles, value, draft)` | `(native_draft, audit)` for `full_writer.expand(payload, native_draft)`. An invalid draft raises `ValueError` atomically. |

Here `wc` is `medharness._writer_contract`. When there is no optional W1 request,
the coordinator can keep the original Writer. Ordinary one- or two-U sentences
remain valid. A P must be the sole ID in its sentence and must have been allocated
by this replay. Expansion substitutes its two ordered U IDs, preserving sentence
text and allowing the native writer to expand the complete original paths.

## Review contract

S46's `comparison_units._offer` supplies the question, eligible paths, whitelisted
sources, report identities and baseline wire checks. Each path has a nonempty
result prefix followed by exactly its context suffix in native order. Titles
cannot be results. The only added input is `matrix`. Card prose stays out of review.

Enumerate U:S results in card and then result order. Take unordered combinations
in that order, keeping only pairs whose S46 identity sets are disjoint. These sets
include normalized record identifiers, titles and result text. An S on two U paths
has two distinct addresses. Each M fixes `left` and `right` once. For example,
`M1` might bind `U1:S1` and `U2:S5`. If more than 20 pairs qualify, decline the
entire matrix. Local generation has 3072 tokens. Each serialized request must fit
32,768 bytes after reserving its `wc.CAP` and 1,024 additional bytes.

Pass a decoded JSON object as `value`. Require unique keys during decoding, e.g.
with `json.loads(raw, object_pairs_hook=full_writer._unique)`. A dict cannot reveal
duplicate keys discarded by a permissive parser. Every offered key is required
exactly once, with only `comparison` and `outcome`. A two-row example follows.

```json
{
  "M1": {"comparison": "descriptive_only", "outcome": "sorting time at dawn"},
  "M2": {"comparison": "uncertain", "outcome": ""}
}
```

- `non_comparable`, `skip` and `uncertain` require the empty string. Any protocol
  error closes the entire review. The schema allows strings up to 80 characters.
- `co_direction`, `qualified_contrast`, `discordant_points` and `descriptive_only`
  require a unique, exact question phrase. Include adjacent words to distinguish
  repetitions. Each positive undergoes S46's exact `_locate` and one-row `prepare`
  independently. A failed locator, including an empty positive, rejects just that
  row. No phrase completion, relabeling or alternate selection occurs.
- Count collisions across all individually eligible positives before removing any.
  Reject every member sharing an unordered S pair or an unordered pair of native
  record IDs and identical question offsets. Negatives and failed rows reserve
  nothing. More than four survivors closes the offer without truncation.
- Pass survivors in numeric M order, independent of reply order, to S46
  `prepare` and `expand`. Only S46 builds the P units, Writer instructions and
  schema. The writer sees the located question slice, checked addresses and an
  unverified comparison label for each optional P. A combined wire failure
  declines all survivors.

## Audit keys

| Key | Meaning |
| --- | --- |
| `status` | Overall outcome from the list below |
| `paths`, `reports`, `pairs` | Eligible paths, native reports and eligible M count. Counts start at zero until the corresponding stage runs. |
| `review_bytes`, `writer_bytes` | Present when the matrix request or final S46 Writer request was serialized, including an over-limit attempt |
| `invalid` | 1 for an invalid input projection or review protocol, otherwise 0 |
| `proposed`, `skipped` | Positive and negative decisions after protocol validation |
| `surviving`, `accepted` | Collision-free positives before the cap and number actually assigned P IDs |
| `rejected` | Count of M entries marked rejected. With a valid reply this is `proposed - accepted`. A protocol error rejects all offered rows. |
| `matrix` | Empty before an offer. Each offered M has ordered `witnesses` (two U:S strings) and exactly one of `negative` (label), `rejected` (reason) or `unit` (P ID). |
| `units` | Unmodified accepted S46 P mapping. Each entry contains ordered `witnesses` and `at`, a zero-based half-open question character range `[start, end]`. Empty on decline. |
| `selected` | Added by `expand` only. List of `{position, unit}` for P selections in draft order, with one-based sentence positions. |

Overall outcomes are grouped by stage.

- `invalid_input`, `s46_ineligible` (including no disjoint reports or an inherited
  wire failure), `pair_limit` or `review_limit` prevent an offer.
- `review_shape` (including invalid UTF-8) or `negative_outcome` marks all offered
  rows rejected with that protocol error.
- `abstained` means all negative. `no_survivors` means every positive failed.
  Individual rejection reasons are `empty_outcome`, `outcome_padding`, `no_letter`,
  `not_in_question`, `repeated_outcome`, `word_boundary`, `single_writer_limit`,
  `ineligible`, `duplicate_pair`, `duplicate_target` and `duplicate_pair_and_target`.
- `over_capacity`, `writer_limit` or `writer_ineligible` marks each remaining
  survivor rejected with that reason. Only `ready` provides a W1 triple.

Audits expose no source prose, raw proposals, positive labels, rejected phrases
or draft text. The identity checks cannot establish study independence, actual
observations, endpoint correspondence or direction. The reader and Writer still
need to check both excerpts. Methods can qualify a linked observation. Titles
and publication dates support attribution only. Differences in significance
cannot establish interaction. Tests use synthetic workshop fixtures only and
do not exercise a backend or measure model behavior.
