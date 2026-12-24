# Complement handoff

Source and tests are fixed at e6d20e9916a429a125a94067e467890dfbcd1a6f. Its parent 2100a3f records the plan on 6d9774e. The off control is configs/full_quality_1224.toml. The only functional configuration change in configs/full_complement_1224.toml is scope_synthesis.offer_complement=true. The run name differs for isolation. This version does not include the post-delivery relation experiment.

## Offline check

~~~sh
sha256sum -c docs/full_complement/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p 'test_full_*.py' -v
~~~

The warehouse fixtures use no live data. The 15 complement tests and 11 baseline tests exercise the real finish, reconsideration, full_writer and render paths with controlled responses. The native transport tests intercept urlopen before any connection. Both success and timeout make one attempt. Separately loading the original scope and reconsider modules reproduced the off-control calls, ordered answer, evidence and rendering for six scripted paths. Calls in that comparison are message, schema and generation arguments, not historical POSTs.

## First possible divergence

Paper selection precedes the pool. The point of intervention here is after scope_pick and preserve and before scope_revision. Use the actual scope_pick prefix only. The caller is responsible for establishing provenance, including the historical order of eligible IDs, original documents and visible spans. Do not reconstruct prior selection from the final submitted answer.

~~~python
from types import SimpleNamespace
from medharness import cli, scope_complement, scope_synthesis

cfg = cli.load_config("configs/full_complement_1224.toml")
pool_event, pick = s.events[-2:]
assert (pool_event["stage"], pick["stage"]) == ("scope_pool", "scope_pick")
pool = {k: row for k, row in pool_event["candidates"].items() if k in pool_event["eligible"]}
facets = pool_event["facets"]
picked = pick["response"]["ids"]
limit = cfg["focus"]["max_sentences"]
selected = scope_synthesis.preserve(picked, facets, pool, limit)
audit, inputs = scope_complement.prepare(SimpleNamespace(cfg=cfg), s, (pool, {}, facets),
                                          picked, selected, limit)
~~~

This function makes no calls. The graph nodes are unused here. None means no extra call. When ready, inputs is (messages, schema). The material fingerprint hashes UTF-8 json.dumps([messages, schema, 320], ensure_ascii=False) and does not include the engine's HTTP wrapper. There is a 28000-byte input guard with no sampling or truncation. It is not a measurement of tokenizer length. The controller must still enforce the actual context bound including reserve. The single optional native call is h.llm.chat(messages, schema, max_tokens=320, retries=1). The native client counts attempts, so 1 permits no retry. A transport exception is logged and propagated. Invalid or truncated decisions cannot add a card. Subsequent calls are conditional on the new state. The 320 cap applies only to the selector, not the net work of two different pipelines.

## Audit and limits

Read scope_merge.complement for the preserved order, offers and exclusions, prior read/check event numbers (one-based), candidate ID, anchor, type, result and disposition. A candidate must have an unambiguous exact report/study binding and no matching negative check. A retained anchor is a point of comparison, not a new proof. Neither number nor direction matching decides novelty. Same-line complementary estimates may be offered. The selector must resolve whether the outcomes, study and conditions really match and whether both matter.

The original picked list is never expanded. The review slate may append a single item. Reserve one slot for contrast. Any challenge to the new item or its anchor blocks it even when an appeal clears the objection. A new double veto cannot grant this item access to an earlier CHECK slot. The former idea of replacing one of the original CHECK candidates was rejected because a common facet is insufficient evidence and an old candidate can be valid.

On the complete State call scope_complement.terminal(s) for structural attribution. It maps the selected C ID through the real single-report projection, draft uses and final_indices. A bound position shows the original path was used. It does not establish that the distinct estimate survived in prose. Conversely another card may supply the same line. A filtered residual, no use and a pre-Writer fallback must be distinguished. A scope-approved card can appear in the native fallback without passing Writer admission. The helper reports writer_fallback separately and does not rewrite the delivery.

The new slate can change how earlier items are reviewed, which pair is compared, later rechecks and the entire draft. A mistaken semantic decision can still select a duplicate or an extension. The mandatory control is the complete original chain with the same upstream. Validate the new proposition, retained facts, both sides and the final article-level render. No benefit, hit rate or running cost has been measured here.
