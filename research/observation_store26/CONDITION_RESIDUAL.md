# S35 · Optional condition cues at W2

Import `render` from `research.observation_store26.condition_residual`. This
research adapter only builds a request. It makes no calls or citation changes.

```python
payload, aliases, _ = full_writer.project(state)
native = comparison_completion.request(state.question, payload["sources"], rows, explicit=True)
new_native, audit = render(state, payload, aliases, uses, rows, native)
```

Keep the pre-W1 `State`, W1 `uses` lists and expanded `{text, source_ids}` rows
after any relation completion together. The adapter rebuilds the W1 projection,
alias map and explicit W2 request, checking types and key order. It collapses
an identical U pair and requires the ordered expansion as a prefix, with known, unique
source IDs throughout. It re-splits every cited address via
`scope_records._validate_sources`. Invalid bindings or stale inputs raise
`ValueError`. The caller authenticates the original state, history and draft.

Only exact single-report expansions can trigger or receive a cue. A question
word must occur in another such report's W1 prose and be absent from **all**
W1 rows citing the receiving report, including mixed and extended rows.
Words are `re.findall(r"(?<!\w)[a-z]{6,}(?!\w)", text.lower())`.

The word must also occur in the local non-title excerpt. Its span must be
the single `conditions` link in the report's unique error-free `study_map`
and occur once in that map's `sources`. It must be context on an exact used
card under `scope_records._roles`. Missing or ambiguous maps and unknown or
repaired checks supply no cue. Any verified result at this position takes
precedence over context for the same span.
Only the first qualifying position per report and span receives a cue.

The detached `(system, data, schema)` is byte-identical with `audit == []`
on a miss. Hits append a fixed guide and only the matching positions gain
`condition_cues`, a list of `{excerpt, terms}` with sorted unique words.
The separate JSON audit has one `{position, excerpt, sid, terms}` per hit in
answer order. Both indices start at 1, with excerpts local to the position.
Word overlap cannot establish applicability or study identity.

## Synthetic CPU check

```sh
GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' CUDA_VISIBLE_DEVICES='' python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module="research.observation_store26.test_condition_residual")
PY
```
