# A binding-only completion for an existing P1 summary

**Limited diagnostic only.** The v1 first-write intervention failed. A single opportunity remains in the original A3 draft. This change is default off. No new generation or scoring took place. See the pre-implementation [plan and stopping conditions](relation-completion-plan.md), SHA-256 `c52f48a35994e678853ede337be03990428a5e316850e5b2a3bda4ab60f54248`.

## Why v1 lost coverage

The closed A3 result lock starts with `5c92ec6c` and the actual record with `77c76e6e`. The alternative first-write schema gave the model a choice. It chose the ordinary two-card form twice. The common direction was absent already at write. The second sentence joined two reports using U5/U7, omitting 33098856#a2 from U4/U9. That source identified the 11-country setting. The completion retained the unsupported number. The existing static check removed the entire combined sentence before Local, leaving only the first study after export. Offering a wider syntax did not protect separate claims. The records do not establish why the decoder chose that form.

## What changes

Set `full_writer.relation_completion = true` only with `enabled = true`, `order = "uses_first"` and `revision = "preserve_explicit"`. Do not enable v1, inline, map, menu, reminder or rebind. Mixed modes stop before writing. The live path remains `Harness.run → full_writer.deliver → export.render`.

The switch leaves write unchanged. A narrow structural test in `medharness/relation_completion.py` identifies one possible copied claim overlapping one of the single-report comparison positions. The established study-map registration and role checks are necessary, never sufficient. A paraphrase, multiple possible targets, mixed-report comparison, missing anchors, static defects or competing result lines yield normal P1 completion. These restrictions deliberately miss some genuine opportunities.

Only at an eligible position does the ordinary editing step become a binding decision. The model can keep the current assignment or explicitly select a direction and the necessary observed lines for every comparison. The choice cannot move or add sentences, change words or drop citations. No other card is offered. The target's existing evidence and exactly one possible result per comparison are visible. The comparison texts and question orient the reader but cannot prove a claim. Partial, repeated, out-of-order or discordant sets leave the binding unchanged. Invalid output or a failed call uses the existing fallback. All candidate rows still face the unchanged static, fresh Local and conditional Whole checks. A veto may remove good material. Whole sees the actual Local remainder. The full fallback can reintroduce an upstream mistake. No historical vote is substituted.

| Snapshot | Draft positions | Complete prompt tokens, P1 → switch | Observation |
| --- | ---: | ---: | --- |
| A1 guarded | 3 | 2634 → 2634 | Unchanged, includes a mixed-report position |
| A2 | 4 | 3638 → 3638 | Unchanged, including the reported pooled analysis |
| A3 | 4 | 2548 → 1619 | One offer at position 1 |
| A4 | 2 | 2084 → 2084 | Unchanged, too few independent sides |

On A3, the intersections of **candidate result addresses** are S5 for U2/U3, S1 for U5/U9, S9 for U7/U10. The last pair shares three lines overall (S11, S3, S9). S11 and S3 describe assignment and endpoint. S5 supplies both schedules and their placebo. S1 explicitly gives rates per month for each dose and placebo in 33098856#a6. S9 gives the treatment and placebo rates per month in 33247955#a7. The original summary U8 has S6, S2 and S5. A unanimous selection could add only S1 and S9 to that position. The 11-country source remains in the second trial's original comparison. There is no need to put it in the generic direction claim. Article excerpts are merged at export, so compare both per-sentence links and the final article table. The order of first citation can affect reference numbering and excerpt order.

The comparison uses the already disclosed failure case. Its topology motivated this restriction. There is no evidence of generalization. Real risks include a mislabeled methods line, different periods, discordant outcomes, and a copied atomic claim mistaken for a summary. Incorrect unanimous proposals plus permissive Local and Whole can still pass. An abstention can also leave the original unsupported summary untouched. Eligibility freezes prose instead of doing normal P1 clarification on this path. It therefore cannot rescue a bad draft or guarantee retention through verification. The synthetic tests exercise these paths, not model accuracy.

## CPU reproduction and bounded handoff

```bash
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export PYTHONPATH="$PWD:$PWD/tests"
PY="$HOME/MedicalHarness/.venv/bin/python"
"$PY" -B -m unittest -q tests.test_relation_completion tests.test_relation_witnesses tests.test_outcome_writer tests.test_preserve_revision tests.test_writer_completion tests.test_writer_delivery tests.test_evidence_menu tests.test_evidence_rebind
"$PY" -B -m scripts.replay_relation_completion --grammar
```

94 tests, including eight new groups, and CPU validation and compilation with local SGLang 1.0.0 and XGrammar 0.2.7. The historical first request and subsequent ordinary completion request reconstruct byte-for-byte on all four checkpoints. The replay verifies the signed snapshots, original card table, exact ordered uses, field order, text, ordered expansion, recorded validity and usage, and a hash of the ordered decoded object. The closed schema and original unique-key decoding make the logical object reconstructible. Uses cannot be inferred just from spans. Whitespace, original response bytes and generated tokens are unavailable. A missing or changed input fails the check.

`scripts.replay_relation_completion.prefixes()` yields the reduced states and verified prefixes. The CLI intercepts the completion without returning any real-case decision. In a separately authorized executor, reuse only `prefix.replay("write", raw)` for the verified first request. Treat its usage and the Writer attempt as shared historical cost, never as a fresh POST. The reconstructed stop status follows from the original validated event. For A3 the shared cost was 2743 prompt and 263 completion tokens in 34.59 seconds. The only changed completion request is `a4238f8d9c84ee735546188903f702f2374a8d92f8fe98342034ee97cbf8a5f5`. Its decoded first-draft SHA is `25416ba645d07a73a70d0500d537594c5f4322a4f85589ad5917b4ff3d69f47b`. No new A1/A2/A4 requests are needed.

The future executor must meter and verify the new completion, Local and conditional Whole separately, up to three calls and 8192 reserved tokens. It must verify each actual context and retain actual replies, the decision audit, final evidence paths and rendered result. No executor is included or authorized here. Losing any of the four arm comparisons or the supported joint direction, adding a false link, or falling back fails this diagnostic.
