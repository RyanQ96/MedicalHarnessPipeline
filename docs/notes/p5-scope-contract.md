# P5.0 — opt-in scope review

```python
from medharness import scope_contract

# s is a verified State just before scope_review, after any extra reads/checks.
# For an archived trace, use scripts.hybrid_checkpoint.before_review(trace)[0].
messages = scope_contract.run(h, s, view="G")  # updates s; does not call a second reviewer
# messages is ready for reviewer.chat(messages); its user content is serialized JSON.
```

This is a new entry point, not a switch in the frozen pipeline. It rebuilds the
menu from the prefix and sends a fresh schema through `study_binding.ask` and
`LLM.chat`. With no options, only `ids: []` is legal. `scope_pool.contract` and the
reviewer's `scope` contain every usable part, e.g. `requirements: [{rid: "R2",
part: "Duration"}]` and separately `nominations: {R2: {status: "UNMATCHED", ids: []}}`.
R numbers identify original one-based positions **within a question's review**.
`unmapped` lists parts without a legal nomination, not gaps proved in the answer.
`INVALID` and `PARTIAL_INVALID` reject non-menu values (zero-based offsets); only
exact IDs reach pick/preserve. Changed raw replies are retained as `raw_response`
on `scope_review`. `EMPTY`, `INVALID_RESPONSE`, `UNAVAILABLE` and `TRUNCATED` do
not manufacture requirements. The original merge, including fallback, is unchanged.
Scientific satisfaction remains unassessed even for selected IDs.

Run `python -B -m unittest tests.test_scope_contract` offline. Set `P5_GRAMMAR=1`
for the optional CPU XGrammar check and `P5_BASELINE` to the pinned retired
`baseline.json` for byte comparison of all 48 legacy facet projections. These
checks do not measure model behavior, scientific support or answer quality.
