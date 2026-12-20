# EF4A | What prevented correct closure?

All results are on 12 synthetic triplets, with one fixed candidate per input. [Frozen protocol](protocol.md) · [Original scores](summary.json) · [Diagnostic only](diagnostic.json)

| Check | Complete positives | False completions | Explicit near-miss rejections | Unknown | Tokens |
| --- | --- | --- | --- | --- | --- |
| A · All facets | 2/12 | 0/24 | 8/12 | 24/36 | 29,757 |
| B · Field checks | 4/12 | 2/24 | 3/12 | 23/36 | 30,875 |
| C · Added review | 2/12 | 1/24 | 3/12 | 24/36 | 33,652 |

Check the confusion matrix for each denominator. A single relevant facet would recognize all 12 positives and close 11 of 24 negatives in error. This illustrates why relevance alone is inadequate. B and C never closed a near miss in this small panel, though both closed incomplete evidence. No arm passed.

All 12 positives passed the shared blind check. Six question plans had empty placeholders and the literal parser rejected each entire question. This affected 18 cases and charged six failed plans. Only 17/36 examples reached field checking. Of the remaining positive losses, T1025 cited a nonliteral statistic and T4101 treated a treatment comparison as a study name. The otherwise paired T6423 with an unspecified control was accepted as if it said placebo. C prevented one erroneous completion for an ambiguous dose assignment, labeled it contradictory despite absent information, and lost two valid answers. It could not restore an omitted edge.

On the retired probes, the original parser left the only usable plan on the case with no nominations. This produced zero eligible candidate-request comparisons. The [post-score parser](shadow.md) recovered 9/12 positives but kept two false completions and explicitly rejected only eight near misses. On 52 diagnostic pairs from 11 retired candidates it accepted one link. Three checks were truncated. The second possible match was an unconfirmed discontinuous request. No repaired score qualifies for promotion.
