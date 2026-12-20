# Report and effect measure handoff, S-01 / A-01

Base commit `fff11ad2228115494fc5a4357d05c67f8ff9a024`. This is a CPU-only engineering check on invented records. No archived question, label, model, index or submission is required. No behavior change is enabled by default.

## Integration

Use the state after the last late action in `Harness.run`, immediately before `full_writer.deliver`. The optional `[report_contract]` setting `shadow = true` appends one diagnostic event only. In this mode the original and B2 receive their existing inputs unchanged. The opt-in projection below prepares a separate experimental payload. Nothing enables it for inference.

```python
from medharness import report_contract as contract

state = contract.from_trace(trace)  # CLI trace, before full_writer
audit = contract.build(state)       # no per-side assignment without question slots
payload, aliases, excluded = contract.project(state, requests)
```

Use only pre-Writer states. The adapter ignores extra CLI fields such as cost. A completed Writer event is an error. `requests` is a list of sides, each a list of dictionaries containing field and phrase, as returned by the existing requirement planner. The synthetic suite supplies those slots directly. Neither entry point calls a planner. Each phrase must have a unique, quantity-safe location in the question. Repeated or unanchored phrases fail validation. No report ID, estimate or citation is inferred from a question.

### Atomic result and verification

* Reuse `evidence_map.build` through the first scope pool. It validates the earlier reader window, result/context split, saved quotes, report key and recorded check. Later reads cannot retroactively validate an earlier check. Only accepted report or study checks provide roles. A study check can acquire extra context during verification, so derive context from the actual candidate suffix.
* Rejoin each final row by exact text and complete ordered path. Rebuild the selected span addresses with the actual Harness splitter against the records already in memory. Invalid provenance raises in the direct API. The shadow hook logs an error and preserves the answer.
* `rows` retains every final position, with one-based check, claim and accepted reconsideration event numbers. The primary kinds are `bound`, `role_conflict`, `claim_only`, `late_only`, `unlinked` and `cross_report`. Repeated checks with the same roles remain separately countable. Conflicting splits do not produce result roles. Exact late and claim histories are also present on bound rows. An absent role link leaves the verification history unresolved. It does not establish that no previous check took place.
* A late added title or different wording breaks the earlier role join. Reconsideration's any-request link cannot establish these roles. Multi-report final sentences have no Writer card. Unselected accepted check numbers remain in the audit only. They imply neither eligibility nor answer quality.

### Question scope and local evidence

The stage field contains explicit original report or extended/long-term follow-up **title hints** with character offsets. A title and indexed year identify a publication. They cannot establish an observation. Routine observation length, the primary endpoint and an earlier publication date do not identify an original report. A neutral or mixed title remains unresolved. Missing an explicit label can limit recall.

The measure recognizer handles directly labeled hazard ratios, risk ratios, odds ratios and acceleration factors. The result line alone supplies the point estimate. An accepted sentence must contain the same label family and numeric value to align. A context mention, an interval bound, a different measure with an equal number or a second result in the same line cannot supply the missing link. Explicit methods-only headings are excluded. This limited recognizer cannot decide whether all unlabeled text reports an observation, disambiguate arbitrary language, or certify an interval, adjustment, patient group or direction.

* Without slots, the question yields only hints and every row has an empty list of links.
* With slots, links compare **only the supplied fields** on a single edge. `aligned` requires a locally named study and a statistic, with all supplied fields aligned. `incompatible` marks an explicit conflicting type, value or report label. Otherwise the state is `unknown`. Unsupported and compound qualifiers stay open. Incompatibility is local to that edge. It never removes a finding or paper.
* Alignment is a structural signal. It cannot mark a scientific requirement satisfied, certify that a plan has all needed slots, validate a generated claim, or prove that two samples are independent. Single-line co-occurrence can still be ambiguous. The comparison requires **ordered** side-to-card proposals, which the frozen Writer does not explicitly supply. Do not assign sides by guessing the order of a generated sentence.
* `project` preserves the original cards, source table, aliases and exclusions. Only that card's existing S identifiers enter its result and context fields. `comparison(payload, uses, request_ids)` audits two explicitly assigned requests before flattened citations. One missing side, duplicated or foreign ID, unresolved role or same PMID cannot yield a ready cross-report pair. A comparison of two follow-up periods from one paper may be valid but remains a separate review task. Distinct PMIDs never establish distinct trials. The relation always stays unassessed.

## Action boundaries

| Observation | Existing evidence or missing source | Next admissible action |
|---|---|---|
| Checked result and condition are both in that card | A wording omission is possible | Inspect that claim and its own citations before rewriting |
| An unselected check or another line in the same report may help | Coverage is unknown | Review the specific candidate or reread the same paper and reverify a new binding |
| Correct paper is in the retrieved pool but outside the window | The card cannot recover it | Re-rank and read that paper |
| Only a different follow-up or different estimand is bound | The present edge cannot fill the requested comparison | Check for the correct report and measure upstream. Retrieve more only after establishing absence from the available pool |
| The evidence cannot decide | No justified automatic action | Leave open for review |

This module does not search the pool, declare a globally missing paper, change selection, attach extra references, or reject prose. Tests call the real check constructors with synthetic callbacks and compare all four frozen B2 request bodies plus the actual competition export with shadow off and on. The experimental projection is separately serialized with the real Writer schema. No performance or generalization claim follows.

## Reproduction

Run `python -B -m unittest tests.test_report_contract` with the existing full-writer dependencies. Use `sha256sum --check docs/results/report_contract/contract.sha256` from the root. Test cases cover scope, missing evidence, conflicting and repeated verification histories, exact provenance, swapped or absent sides and unchanged calls and exports. The independent retired-panel audit must report the entire denominator including unlinked cases and validation failures. It must stay separate from these synthetic fixtures.
