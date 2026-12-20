# A-01.2 · Restore one rejected citation path

This opt-in change starts at `6b88cd31046aeff1b97c7f2794b57e7822978952`. The baseline remains the complete B2 answer after both checks. The earlier menu expansion could disturb correct sentences even when no new card reached the answer. Here the Writer and completion receive the original menu. A proposed repair keeps the exact post-completion sentence, with its full scientific claim still subject to independent verification.

## Live and replay interfaces

Use a fresh copy of the same pre-Writer State after all late actions. Only the following Writer configuration enables this repair.

```toml
[full_writer]
enabled = true
order = "uses_first"
revision = "complete_comparisons"
evidence_rebind = true
```

Leave `evidence_menu` off. The two options are mutually exclusive. Nothing changes in the default configuration. The normal path runs through `Harness.run`, `full_writer.deliver` and `export.render`.

For a CPU-only eligibility check use the B2 final event or its business fields and the original, parsed local reply value.

```python
from medharness import evidence_rebind, full_writer
audit = evidence_rebind.plan(pre_state, b2_outcome, local_reply["value"])
```

The input must be the pre-Writer state. A recorded outcome alone lacks the complete ballot. An invalid join, unresolved check or failed B2 cannot authorize any repair. The caller must verify original archive hashes and request identity. The pure diagnostic only tests consistency. It does not authenticate an external vote.

For a verified replay call `full_writer.deliver(h, state, backend=callback)`. The callback receives the tag and the exact POST bytes. Return the same fields as B2, namely prompt and completion counts, finish reason in `finish`, and parsed `value`. Require byte equality to the archived request before returning each archived response. Stop on any mismatch. Never regenerate a missing response. Use a separate directory for any authorized new calls.

| Tag | Request | Accounting |
| --- | --- | --- |
| write, complete, local, whole | Unmodified B2 sequence, including original early exits | Replay only in a paired test |
| rebind_local | Existing local verifier, exactly one case, original position | At most one new request with cap 3,072 |
| rebind_whole | Existing whole verifier, all B2 survivors plus this case at its original position | At most one new request with cap 3,072 |

The opt-in implementation does not start services. It uses the existing backend or configured local clients. The controller must authorize and distinguish physical requests from archived returns. No new Writer call, retry, reranking, retrieval, model or threshold is part of the intervention.

## Decision and audit

1. Require successful B2 with at least one delivered sentence. Recreate the original aliases and validate both drafts' ordered citations, deterministic flags, the full local vote and retained indices. Consider only an isolated `unlocated_number` or a literal false in a resolved local ballot. A whole-only rejection, missing vote, transport failure or empty delivery cannot trigger repair. A false vote can have many causes.
2. Compute the unchanged A-01.1 menu offline. Its existing order, one-card-per-facet rule and four-card limit define the option set. Uniqueness applies to that set only. Require exactly one feasible pair of rejected position and intact new card across the answer. Require a shared original review facet and eligible first-pool IDs. Exclude a double scope veto. Never substitute a different report or assemble fragments of multiple cards.
3. Require a unique accepted result/context split, explicit empty flags, a preceding matching read and reconstruction of the added card from the stored document. Its path must strictly contain the entire old sentence path and add non-title material unseen by the base menu. Every old card must map uniquely by text and ordered citations. Independently checked old cards must share the exact ordered result IDs. Two redundant old cards can become one complete card only when both qualify.
4. An old card with only claim history can identify the original citation path. Require its sole non-title line to equal the sole checked result on the new card. Reject conflicting roles, ambiguous decisions, post-decision evidence or an untraceable candidate. Require an exact supported check followed by the retained decision under the same sentence ID before the first pool. Preserve any warning flags in the audit. This history never certifies the new sentence. Require missing numeric tokens in additional non-title excerpts. Numeric presence cannot establish an effect, group, time point or causal relationship.
5. Recheck the deterministic constraints and the proposed sentence against only its own new excerpts. Recheck the whole answer with the original surviving sentences unchanged. Every position must survive, with safe residual context. Any rejection, malformed response, timeout, truncation or over-budget response abandons the entire repair and retains the already delivered B2. No repair means identical export bytes. Insertion can renumber article references by first occurrence. Compare canonical sentence bindings as well as the article-level export.

The terminal `full_writer` event keeps normal delivery fields at top level. The opt-in `rebind` block records the original B2 business fields in `baseline`, its verified local reply in `local_vote`, the decision in `plan`, extra attempts and status. It is absent for an early B2 fallback. Positions, facets and event numbers count from one. The plan traces old and new IDs, original check and decision events, shared raw and cleaned facets, original result/context lines and skipped options. For `status=delivered` inside `rebind`, the top-level candidate, aliases, uses, flags and retained indices describe the repaired delivery. The first draft remains historical. Otherwise the original B2 delivery stands. Each tagged event records the request digest, validity and available usage. Total attempts include archived calls. Charge only real calls to the physical budget.

## Verification and decision boundary

Run `python -B -m unittest tests.test_report_contract tests.test_evidence_menu tests.test_evidence_rebind` and `sha256sum --quiet -c docs/results/evidence_rebind/rebind.sha256`. The parent Writer SHA-256 is `b8bdd866fc73bf76b13194bfba6e63c69cf3a123fdbf5033b760e59b38c13e41`. The previous manifest stays at its parent revision. The new manifest accounts for the opt-in Writer integration. Synthetic wire and render controls use the frozen parent's actual code. The tests exercise the real delivery and render functions with scripted responses.

This is a CPU engineering handoff. The isolated implementation uses no evaluation targets, real questions, scores or inferred scientific labels. It leaves out cross-report substitution, unsupported rewrites and gaps requiring more retrieval. Approval requires a separate paired assessment against B2 and the complete original with all unchanged questions retained. Track restored and lost grounded targets, per-sentence support, attribution, scientific conditions, fallback and incremental cost. No score gain or default change follows from these tests.
