# A-01 · Additional evidence cards for the full Writer

This isolated CPU implementation starts at `09e7784422a54c9ead439b9ae11109ddf2448d9c`. The earlier S-01 manifest remains unchanged. Keep all questions in the denominator even when nothing is added. No actual research question, model inference, retrieval or outcome was used for this implementation.

## Integration and controls

Start each variant from the same complete state after late actions, before the first full Writer event. The complete original renders that state unchanged. Frozen B2 uses the existing options without the new boolean. For the menu arm use the following configuration in the ordinary `Harness.run` path.

```toml
[full_writer]
enabled = true
order = "uses_first"
revision = "complete_comparisons"
evidence_menu = true
```

`full_writer.deliver(harness, state, backend=...)` accepts the existing backend contract. To prepare the first request without inference use the following interface.

```python
from medharness import evidence_menu, full_writer
from medharness import _writer_contract as protocol

payload, aliases, excluded, audit = evidence_menu.project(state)
if payload["cards"]:
    wire = protocol.wire("write", full_writer.instruction(options),
                         payload, protocol.schema(payload, "B"))
```

Here `options` is the full_writer table above. An empty base menu keeps the existing no_single_report fallback. The schema generator is unchanged. Available card IDs and the associated dynamic limits follow the menu. The first prompt exposes only the question, ordinary cards and their original sources. S-01 classification, role labels, facet text, historical judgments and audit data never enter that prompt.

## Selection and provenance

1. Build the original single-report projection. Its exact card keys, order, aliases and excluded positions stay fixed. Determine which facets have an original card by exact text and ordered span path. A historical merge is not the final state.
2. Use only the first scope pool. Reproduce the original cleaned facets from the preceding successful review. Each addition requires a real candidate ID in that facet and the pool's eligible list. Match revision and appeal before the end of this scope pass. Exclude only their intersection of nonempty objections from successful calls. A single objection does not qualify.
3. Traverse facets absent from the original cards first, then the remaining facets. Keep facet order within each group and the original order of IDs inside each facet. Select the first qualifying candidate per facet, at most four per question. Skip duplicate text plus ordered path, identical citation sets, and candidates with no source new to the original cards. Overlap with earlier additions is allowed unless the citation sets coincide.
4. Require one report and an exact accepted report or study check with a single unambiguous role split. The prefix mapper checks the corresponding earlier reader window and local attribution. Reconstruct all source lines from the stored document. A claim decision, scope nomination or late check alone cannot supply that proof. Preserve the entire binding. No context is copied across findings.
5. Append U IDs after the existing cards. Assign new S IDs in the frozen source hash order after all old IDs. Shared spans reuse old aliases. No source enters the answer or evidence list solely by being offered. Existing completion, local and whole checks determine which bindings survive. A failed draft or verification follows B2's original fallback behavior.

## Audit and scope

The final `full_writer` event includes `evidence_menu` only under this option. The audit distinguishes `expanded`, `unchanged`, `invalid_history` and `no_single_report`. Invalid extension history discards any partial additions and retains the baseline menu. A broken original projection still follows the original failure path. Report all such cases.

* `review_event`, `pool_event`, `scope_decisions`, `vetoed` identify the source of nominations and effective exclusions. Event and facet positions count from one. The veto list covers the whole pass. The skipped list covers only candidates visited before the facet or question cap was met.
* `added` carries raw and cleaned facet positions, original presence, candidate and card IDs, PMID, prior read events, accepted check events, ordered result and context lines, new canonical spans and the Writer aliases. Verify usage against the final event's `uses`, `kept`, `final_indices`, `fallback` and the exported bindings. A new card can share references with existing cards. Distinguish use from actual incremental citations and whole-answer improvement.
* A nomination says nothing conclusive about scientific fit. Matching a field, exposing a passage or choosing a card does not establish that the intended report, statistic or comparison was answered. The S-01 regular expressions do not participate in this selection.

## Offline checks

Run `python -B -m unittest tests.test_report_contract tests.test_evidence_menu` and `sha256sum --quiet -c docs/results/evidence_menu/menu.sha256`. The fixtures use invented documents and a stub in place of local model transport. Frozen B2 digest controls come from the original delivery source at 09e7784, SHA-256 `b5724f6684fcd372cd7f3ac6e41927e47851ab4706b2c26fd9e3f0d005fd4fb8`. They cover success, interrupted completion and both rejection stages. An unused new card changes only the first request. A chosen, admitted card can change real export references. No average performance claim follows from these tests.
