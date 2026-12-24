# Direct comparison slot in the first R2 read

**Design only.** Base `c871718349dbe4b77feac127f8a0a83be2fcbf5d`. No code, run or model result.

## Decision and limit

Reserve `F0` as one optional **observation** facet in the initial pointer read, outside the Plan namespace F1…Fk. The hypothesis is that forcing a question-level comparison into a component facet discourages selection of a visible direct finding. R2 can already carry the same lines under a component. The gain to test is more faithful selection and retention. No new evidence becomes available.

Keep one array. A separate optional array would allow nine rows unless the joint limit were enforced separately or an ordinary slot reserved. A new plan facet would change retrieval. A null facet would complicate the existing string-keyed Writer lookup. F0 instead keeps the current row shape and addresses.

## Minimal future edits

1. In `medharness/fast_core.py:198–223`, under an off-by-default R2-only option, append F0 to a fresh copy of the initial observation's facet enum. Keep the question, facet map, window, GAP instructions and search schema unchanged. Add only this definition before the unchanged GAP suffix.

> Use F0 at most once in observations only, within eight, if no listed facet fits a requested
> comparison, heterogeneity or agreement test. One report must directly give its own finding
> for the matching outcome, groups, contrast, period and measure. Put the finding in result and
> needed definitions in context. Plans, differing significance levels or pooled means alone cannot
> establish interaction or equivalence. Keep required arms, nulls and conflicts. Never search on F0.

2. At `fast_core.py:226–258`, count F0 rows in the schema-valid original array before binding. Zero follows R2. With multiple F0 rows, exclude all such rows with their original positions and a reason. Never choose one arbitrarily. Retain ordinary observations in order. A sole F0 follows the existing overlap, attachment, single-report and ordered-ID checks. A bad binding is dropped with its original reason. Keep raw events. Do not relabel a rejected row or refill its slot. A malformed envelope, unknown ID, ninth row or F0 as search.facet still fails the existing whole-response schema check. No retry.
3. Never add F0 to `challenge_cards` at `fast_core.py:242–245`. Keep the **pre-normalization** ordinary set for the existing challenge. Do not mutate `s.plan` or the original facet map. The new enum value stays out of Screen, window probes, conflict pairs, query grounding, supplemental facets and supplemental output choices (`fast_evidence.py:94–102,154–171`, `fast_core.py:421–431`). For identical ordinary rows and search, the challenge decision must be identical. A joint read still generates free-text search and can change actual decisions. No automatic search for an absent F0.
4. Only if F0 survives, pass a private copy of the facet-name map with F0 named **Question-level comparison** at the call into `_compose` (`fast_core.py:436,273–281`). Neutral scope label only. Keep the issued U in original observation order with its original links after the standard R2 overlap normalization. No passing status, extra claim, synthetic citation or forced use. Local and Whole see only the resulting normal links. The Writer, static checks, Local, Whole, export and absence of atomic fallback remain unchanged.

The original duplicate check includes facet (`fast_core.py:192`). A relabeled path can therefore repeat evidence. Do not count repeated or relabeled coordinates as new evidence or independent support. Record this as a failure mode without changing R2 deduplication. Mechanical checks cannot prove the question asks for a test, the endpoint matches, or the report really states the claimed result.

## Bounds

* Eight ordinary rows remain legal. One F0 leaves at most seven ordinary rows in that read. No ninth slot, per-row increase, spill into the supplement or automatic replacement. At capacity, preserving every earlier row and adding an independent finding is impossible. Count displacement as a loss.
* Same 1–3 result and 0–3 context lines per row, one report, 18500/11500 window bytes, 8+2 rows, six or seven calls and 2944/3584 reserved completion tokens. Initial read 1088, supplement 640. Existing 32768 context guard applies. A direct result that needs more lines than a row allows may remain unavailable.
* For the literal definition above with one leading newline, initial system +473 UTF-8 bytes and compact enum +5 bytes. Replacing F1 with F0 costs zero extra label bytes in a row. Adding the Writer map entry costs 33 bytes if the other labels remain present. Actual choices can change content, search, length and truncation. No token or latency claims.

## Predeclared warehouse counterexamples

| Visible material and request | Expected selection or failure boundary |
|---|---|
| Facets cover Dock and Yard separately. A joint stock audit reports no detectable difference in their wrap versus rope damage contrasts and defines the common period and unit. The question asks whether effects differ. | One optional F0 with the audit's test result and its own definition lines. Keep each depot's requested estimates and negative findings. Failure to detect a difference is not equivalence. |
| The audit only plans the test, or supplies a pooled damage rate without comparing contrasts. | No F0 for heterogeneity. Marking the method as a result can still pass address checks. |
| Dock shows a significant decrease, Yard a nonsignificant decrease. No direct test. | Two ordinary rows can support a qualified description. No F0, no interaction claim. Do not force matching facet IDs. |
| A comparison uses annual pallet losses instead of weekly crate splits, or borrows a definition from a second audit. | No F0. Mixed reports must fail binding. Within-report endpoint or time drift still needs semantic judgment. |
| A dedicated comparison facet exists, or only one warehouse count is requested. | Use ordinary facets. No quota or artificial gap. |
| Eight essential component findings, two possible direct tests, or the very same result linked under F1 and F0. | Preserve the eight when needed. Multiple F0 rows are inadmissible. Repeating a path does not add evidence. |

## Falsification before any follow-up

Require exact disabled R2 wires. With the same ordinary observations, no F0 and identical search, only the initial read contract and instruction may differ. Compare zero versus one F0 with the same ordinary rows and search to verify isolation of the challenge and supplement. A same-facet conflict must neither appear nor disappear merely because F0 was attached. Include mixed-report, duplicate, overlap, capacity, invalid search and truncated-output controls. Preserve per-sentence support and the actual Whole remainder.

A later authorized comparison would have to trace a previously omitted visible finding through selection, U linkage, a warranted claim, both checks and export. Track newly exposed lines separately from mere label changes. Stop if there is no opportunity, only relabeling, displacement of essential results, new unsupported comparisons, lost conflict or an additional failure. This tests a representation plus its definition, not the isolated causal effect of an enum. No inference is proposed here.
