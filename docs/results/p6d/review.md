# P6.D | Two checks on structured generation

**Keep the competition configuration unchanged.** Moving the action field changed the evidence that Qwen emitted, while every final action remained omit. Removing the array bound did not yield shorter answers. These are output checks on six previously used development questions. There was no medical scoring, downstream admission, competition export or training in P6.D.

[Inspect the full P6 answers and double readings](https://artifacts.internalmeta.com/a/2314313395803353) · [Inspect the earlier P5.M model comparison](https://artifacts.internalmeta.com/a/1497304192507116)

## 1. Putting the result before the action

The two plan requests have identical prompts, evidence, schemas as parsed JSON, required lists, enums and output budgets. The nested properties occur in different orders on the wire. The first final JSON response for each request was parsed with field order preserved before storage.

| Observation | Current original control | Reordered properties |
|---|---:|---:|
| First field in each returned record | action, 32/32 | id, 32/32 |
| Result pointers emitted | 0 | 32 |
| Result quotes present verbatim at the named source | 0 | 16 |
| Context pointers emitted | 0 | 29 |
| Context quotes present verbatim at the named source | 0 | 25 |
| Rows with an exact result and all provided context quotes exact | 0 | 15 |
| Rows ultimately marked omit | 32 | 32 |
| Rows usable as keep or correct after validation | 0 | 0 |
| Completion tokens | 1,086 | 3,425 |

All 32 responses at the row level followed the corresponding property order. Five of six original-control plan objects exactly reproduced the historical parsed object. None of the six reordered objects equaled the same-batch control. The original archived objects were reserialized, so the original historical response key order cannot be reconstructed from them.

For the migraine question, one proposed quotation combined the 70 mg and placebo changes while skipping an intervening 140 mg arm and changing the wording. The excerpt contains the two estimates, but the string is not a verbatim quotation. For the infarct question, all five result pointers were verbatim, including the change from abundant cells at day 10 to few cells at day 30. Every one was marked omit anyway. The prompt required a null result on omission, but the schema permitted that inconsistent combination. Neither a validated location nor a nonempty plan proves a correct medical assignment.

## 2. Removing only the decoder's ten-sentence limit

The Writer prompt continued to request at most ten sentences. The independent output validator still rejected responses over ten. Only the JSON schema's maxItems property was removed. Every returned sentence put source_ids before text in both conditions.

| Development question in frozen order | Original control | Without maxItems |
|---|---:|---:|
| W16 · 1 | 10 | 10 |
| W16 · 2 | 7 | 10 |
| W14 · 1 | 10 | 10 |
| W14 · 2 | 6 | 10 |
| W12 · 1 | 10 | 10 |
| W12 · 2 | 10 | 10 |
| Total sentences | 53 | 60 |
| Total citation links | 144 | 169 |
| Completion tokens | 3,332 | 3,844 |

Every Writer response met the structural limits. No repeated citation within a sentence, unknown ID, missing ID or exactly repeated sentence was observed. This does not rule out semantic repetition. No contemporaneous control reproduced the exact historical prose. One of six same-batch pairs had identical prose and links. Neither the array limit alone nor its removal explains consistent sentence length.

## 3. What to change next

| Finding | Affected interface | Next test |
|---|---|---|
| A result can be correctly located and still discarded | Planner action and quote fields | Give the Writer deterministic references to the existing results. Test whether the order of source choice and prose changes preservation. |
| The explicit array cap alone does not explain length | Writer instructions and constrained decoding | Keep the same short answer target for both arms. Report actual length, redundancy, grounded coverage and quality separately. |
| Most same-request Writer text changed across batches | Comparison and measurement | Include contemporaneous controls and never select the best rerun. |

## 4. Resources and boundary

24 serial calls used the local Qwen3.5-35B-A3B snapshot with thinking off. All 24 stopped normally. Total usage was 77,332 input and 11,687 completion tokens. Wall time including startup and shutdown was 198.1 seconds. Each factor had three original-first and three variant-first questions. No replacement calls, probes, GPT, new data or medical-expert requests. The original P6 scores remain frozen.
