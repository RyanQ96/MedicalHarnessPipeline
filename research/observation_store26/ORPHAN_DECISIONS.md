# S33 · Explicit decisions for S32 leads

The paired change is confined to the local review before W1. S32 encodes a
non-selection by omitting a lead. S33 requires a disposition for every lead.
The question, record ID, title, year, held abstract lines, lead order and
selection rules come from S32. There is no quota for selections or context.

## Reply

For a fictional offer with leads `a3` and `a7`, a mixed reply could be

```json
{
  "decisions": {
    "a3": {"disposition": "other_scope", "context": []},
    "a7": {"disposition": "select", "context": [{"line": "a0", "role": "identity"}]}
  }
}
```

- `select` requires the same direct support and scope as S32. A self-contained
  lead takes `[]`. Otherwise give only necessary other held lines from this
  report, each once with one role from `identity`, `population`, `arms`,
  `endpoint`, `analysis`, `time`. Another lead may supply context. A shared line
  must appear on each path that needs it.
- `other_scope`, `not_requested`, `not_result` and `uncertain` each require
  `context: []`. Use `uncertain` for ambiguity. All leads may abstain.
- Missing, repeated or extra keys, extra fields, invalid types or dispositions,
  self-links, repeated context addresses within a path and out-of-menu lines
  or roles invalidate the **whole** reply. Reject duplicate object keys during
  decoding with `json.loads(raw, object_pairs_hook=full_writer._unique)`.
  An ordinary decoded dictionary has already lost duplicate keys.

## Replay

1. Call `offer(state, native, leads)` with the original pre-W1 state, its exact
   native triple and the same ordered nomination as S32. Keep the returned
   `Review.wire` as `sent`. If there is no offer, use `None` for both `sent`
   and `reply`.
2. For independent inspection, `translate(review, reply)` takes the offered
   review and decoded reply. It returns a fresh S32 `{"results": [...]}` in
   offered lead order, preserving selected context lists, or raises
   `ValueError`. All abstentions translate to `{"results": []}`. Keep the
   original reply to distinguish the abstention choices.
3. Call `prepare(state, native, leads, observation_wire, selection, sent, reply)`
   with the original S24e.1 observation inputs and the **S33** bytes and reply.
   It rebuilds the offer and checks exact bytes before translation. It applies
   the choices through unchanged `orphan_map.prepare` using the original S32
   wire reconstructed locally. No request is dispatched.

The returned `Projection(native, request, audit)` is S32's. Equivalent selections
produce identical W1 bytes, aliases, paths, anchors and audit. No S33 labels
or instructions reach Writer. Abstention, stale bytes, invalid replies and
budget failures preserve the original native triple and the exact
`choices.render` control for the supplied inputs, with the S32 `no_op` audit
and empty cards. Earlier observation failures retain their reasons. An
unrenderable control, including a prior Writer event, raises `ValueError`.

## Limits

S32's 24-line bound and complete-request byte checks still apply. The larger
decision schema can exceed the local budget even when S32 fits. This yields
`review_budget` without truncation. Byte checks do not guarantee token fit.
The caller owns nomination, completion checks and pairing each actual reply
with its request. Translation alone cannot check freshness. Replay cannot
detect a substituted valid reply or establish relevance, identity, independence
or support. All proposed cards remain unverified.

## Fabricated CPU controls

```sh
CUDA_VISIBLE_DEVICES= HIP_VISIBLE_DEVICES= ROCR_VISIBLE_DEVICES= GIT_ALLOW_PROTOCOL= GIT_NO_LAZY_FETCH=1 \
  python3 -BS -m unittest research.observation_store26.test_orphan_decisions \
    research.observation_store26.test_orphan_map research.observation_store26.test_choices
```
