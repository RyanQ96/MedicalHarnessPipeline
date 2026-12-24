# Pair binding decision

Base 5915b6bced4cb09b2713f902a8b004d1dee8a356. The one change is the Writer response schema in opt-in Pair mode. Preserve messages, role order, all U and S addresses, text, ten total slots, 832 Writer tokens, the parent structural gate, independent Local and keyed Whole, and export. Keep the original wire on single-report inputs. No changes to other modes.

This intervention cannot establish the correct report for a sentence, match analyses within a report, validate statistical inferences or recover an omitted comparison. A relation may still be unsupported, use the wrong endpoint, or lack an earlier result. The model can still mislabel an item. No role conversion, new links, reordering, sentence salvage or fallback.

## Options before implementation

* Enumerating exact arrays requires the sum over reports of the ordered selections of one through four units. A single report with ten units has 5860 paths. Nine plus one has 3610. Restricting that split to 256 subsets excludes valid orders. Array-valued enum decoding would also require separate validation.
* Keep the same item shape and discriminate result and relation by their singleton role enums in anyOf. Within result, apply anyOf to the **entire** uses array, one alternative per report, each listing only its U identifiers. A union at item level would still admit mixed reports. The relation branch retains the old uses schema and all old structural checks including the two-report minimum. Report membership uses the same verified Reader binding as Pair. No extra discriminator in the completion.

Compact JSON response_format byte counts include the old wrapper. The ordered column uses array-valued enum. The flat column duplicates the result object for each report. The grouped column factors out the role and text. These bytes are transport metadata. They do not enter the current message-byte context guard.

| U counts per report | Pair | Ordered | Flat | Grouped |
|---|---:|---:|---:|---:|
| 2+1+1 | 494 | 746 | 1264 | 934 |
| 1 each across ten | 525 | 796 | 3069 | 1542 |
| 2 each across five | 525 | 918 | 1824 | 1152 |
| 4+3+2+1 | 525 | 2074 | 1575 | 1074 |
| 5+5 | 525 | 8736 | 1077 | 918 |
| 1+9 | 525 | 78284 | 1077 | 918 |

Choose grouped for a bounded schema and identical legal completions. No new stage. The tightest message budget and actual response tokens remain unmeasured. Shared JSON prefixes require a decoder that retains viable alternatives until the U is known. Validation against standard JSON Schema cannot certify decoder behavior or speed.

## Offline checks and stop

Use invented inventory only. Test mixed reports, noncontiguous same-report order including U1 and U10, one to four cards, cross-report relations, unknown addresses, duplicate IDs, malformed envelopes, ordering and 832 truncation. Show the old gate still rejects directly injected mixed results. Check unchanged calls before and after the Writer given a matched admissible draft, including original Local and Whole failures. Expose a same-report wrong-outcome example under deliberately incorrect votes. Stop at the offline commit. No model or engine test. Do not advance if valid paths are lost, any rejected path gains access, or the target engine cannot enforce the standard contract.
