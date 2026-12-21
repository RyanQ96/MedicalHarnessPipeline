# E-05 · Why a different tie-break cannot fix B1 precision

## Context

**No change to the competition system or the frozen grader.** This is an offline test of a counting rule, not a new board, empirical error rate, score for a submission, or qualification attempt. The [S4 decision](https://artifacts.internalmeta.com/a/1693021399040469) remains a stop. This note isolates a problem that would remain even with perfect labels and perfectly repeatable judgments.

B1 answers two different questions with the same intermediate object. For each reference fact it finds the shortest fully supported set of submitted assertions that proves that fact. It then counts the union of those chosen sets as the numerator of response precision. A valid proof of coverage is not an inventory of every correct, relevant, supported statement in the response.

## Q&A & references

### What is the smallest failure that needs no tie at all?

One reference fact can be established by a direct statement **A** or by two complementary statements **B + C** together. The three assertions are distinct, with no duplicates. Hold the text, group membership, target and response denominator fixed. Only remove the evidence support of A.

| Supported units | Unique shortest proof | Fact precision | Fact recall | B1 F1 |
|---|---|---:|---:|---:|
| A, B, C | A | 1/3 | 1/1 | 50% |
| B, C | B + C | 2/3 | 1/1 | 80% |

B1 rewards loss of support by **30 points**. There is no change to the reference coverage, no alternative tie resolution in either state and no dependence on the ordering of the three IDs. All six permutations reproduce both results with the original scorer. The problem is selecting a shortest proof to count correct response units. Changing the sort order, fixing the random seed or paying for more readers cannot fix this counterexample.

This graph is an abstract input to the counting function. It is not a measured 30-point swing on a real answer. A shorter response after removing a sentence is a different intervention; the denominator would change.

### What did we exhaustively test?

The contract was committed before running the enumeration (`64a45b2`). Each of one or two ordered targets has an antichain of nonempty claim groups, including the possibility that none exists. Within a target no allowed group strictly contains another. Each of one to three canonical claim IDs may be supported or unsupported. The tests assume fixed granularity and no exclusions, repeats or conflicts. All outcomes were checked using the original scorer and independent exact fractions.

| Units × targets | Graphs | Graph + mask states | F1 varies by ID order | Support deletions | F1 gains | Forced gains |
|---|---:|---:|---:|---:|---:|---:|
| 1 × 1 | 2 | 4 | 0 | 2 | 0 | 0 |
| 1 × 2 | 4 | 8 | 0 | 4 | 0 | 0 |
| 2 × 1 | 5 | 20 | 0 | 20 | 0 | 0 |
| 2 × 2 | 25 | 100 | 4 | 100 | 0 | 0 |
| 3 × 1 | 19 | 152 | 0 | 228 | 3 | 3 |
| 3 × 2 | 361 | 2,888 | 216 | 4,332 | 27 | 15 |
| **Total** | **416** | **3,172** | **220** | **4,686** | **30** | **18** |

There were 18,492 calls to the arithmetic counter, **zero model calls**. Each deletion in the original ID order is counted once. F1 dropped 2,700 times, was unchanged 1,956 times and rose 30 times. Coverage never rose. Eighteen gains were unavoidable even if a different tied group could be chosen in each state: the worst post-deletion score exceeded the best prior score. All eighteen had unique shortest choices before and after. The grid counts labeled graphs, not representative scientific sentences. Neither 30/4,686 nor 220/3,172 estimates the prevalence of errors in a benchmark.

### Why distinguish local choices from global order?

On 261 states, different local choices of equally short groups could change the numerator. Only 220 actually vary when assigning one consistent global ID order. If two targets have the same two interchangeable one-unit proofs, both pick the same earliest unit under any one order. Pretending each may choose its own first unit would overstate ID dependence. The test enumerates both possibilities separately.

### What should the next version measure?

The [rules digest](../rules.md) distinguishes precision over response nuggets from recall over reference nuggets. It does not specify an official many-to-many alignment algorithm. A future measurement contract should record two directions explicitly:

1. For each response unit, which part of the reference establishes its correctness and relevance, and does its own linked citation support its actual scope? Count duplicate occurrences in the denominator with no repeated numerator credit. A partial, incidental or stronger assertion does not get credit merely for sharing an endpoint.
2. For each reference unit, which complete set of compatible submitted assertions covers it, and are all necessary members supported? A partial answer is not full reference recall. Multiple sufficient proofs do not earn multiple hits.

For fixed response units, fixed relevance judgments and a fixed denominator, adding support must never revoke earlier precision credit or earlier complete matches. This is a design constraint, not permission to use the union of every conceivable proof: that can reward redundant assertions and still leaves ambiguous semantics. Predefine evidence scope, treatment of partial facts and units, audit these independently before grading, and reject ID dependence and support-deletion gains in regression tests. Validate on independent real text and retain the separate conflict, attribution, safety and whole-answer gates. No version was substituted for B1 here.

### Reproduction

- Contract: `docs/benchmark/E05-counting-contract.md`, SHA256 `82281b048ffd59864a484959df20a5c236741a382e9c5163b4535c105c232194`.
- Frozen `medharness/benchmark_metrics.py` SHA256 `aeeddf3319adc043c2a50178405e5668fbe858de0060d482c07fe4e4adb1f48a`.
- `python -B -m scripts.e05_counter_properties`; `python -B -m unittest discover -s tests -p 'test_e05*.py'`. No cases, grades or readers are used.
- Output digest (B1 canonical JSON): `518b6dc2ce92480244f3e44c03622747eb0489f385460f732247b274661a85c6`. Six tests passed. [B1 execution and release decision](https://artifacts.internalmeta.com/a/29991011523845077).
