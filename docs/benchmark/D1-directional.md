# Grounded Nugget F1 · D1 directional measurement

## Context

This is an isolated local scorer, **not the official matching algorithm**. The project rules digest describes response nuggets that are correct, present in the reference response and supported by the submitted evidence (GNP), versus reference nuggets correctly covered with support (GNR). It does not specify a one-to-one alignment, how implicit facts count, or the official treatment of duplicates. A sentence is a citation container, not a scoring unit. Our Writer limits a generated answer to 10 sentences in its JSON schema. That is a local setting, not a verified contest cap.

B1 used `medharness/benchmark_metrics.py:283–291`: find fully supported groups for each target, choose the shortest, break ties by canonical ID, mark the target covered and add only the chosen group's IDs to a union. Lines 304–321 use the size of that union as the response numerator. This avoided paying twice for one claim reused by two targets. It also wrongly treated a sufficient proof of recall as the exhaustive set of correct response assertions. Selecting the union of *every* proof is not the fix: participating in a proof does not establish that the reference entails the entire claim. Conversely, an independently correct component can be present even if a related target remains incomplete.

## Q&A & references

### What changed?

1. Freeze an answer-only inventory. A claim is an independently assessable proposition with its qualifiers, not one count per number, digit, citation or sentence. Anchor each with an unambiguous literal focus. Record duplicates explicitly. The inventory sees no question, target, evidence or system identifier.
2. Issue three separate requests over that inventory. Evidence support checks the whole assertion against its own sentence's linked submitted excerpts, not the full corpus. Precision checks **reference → response**: for each canonical answer claim, which reference fact(s) entail this entire meaningful proposition? Recall checks **response → reference**: what complete groups of answer claims entail each reference fact? The two matchers see the original answer and literal locations, not free rewritten claims, citations, support decisions or one another's votes. The support reader sees no gold. Only linked title/year may identify a publication; strict results remove label-dependent support. No bibliographic field supplies a scientific result.
3. Compute precision by counting each distinct reference-confirmed response unit that has a supported occurrence once. Count every occurrence in the raw denominator. Compute recall by counting each eligible reference once if any complete group is fully supported, retaining all such groups for review. Harmonic mean is unchanged. Never infer a precision vote by transposing a recall edge. An unresolved flag or absent required ballot fails closed, not with an imputed zero.

### Does one reference mean at most one precision credit?

No such cap is imposed in D1. Suppose the only target can be proved by A or by B and C together, and each of A, B and C separately passes the reverse semantic check. The output inventory stays fixed:

| Supported units | B1 P / R / F1 | D1 P / R / F1 |
|---|---|---|
| A, B, C | 1/3 · 1 · 50% | 3/3 · 1 · 100% |
| B, C | 2/3 · 1 · 80% | 2/3 · 1 · 80% |
| A only | 1/3 · 1 · 50% | 1/3 · 1 · 50% |
| B only | 0 · 0 · 0% | 1/3 · 0 · 0% |

The premise about the reverse check matters. For an abstract nonclinical example, a reference that specifies only “the red total exceeded the blue total” need not entail “red was 9” or “blue was 3.” Those counts might be supported by a cited source and jointly demonstrate the comparison without being reference-confirmed absolute values. If the reference explicitly gives both counts, the reverse decisions can legitimately change. If A merely repeats B and C, resolve redundancy at inventory time, not by counting every restatement as a new result. Intentional duplication in this local policy pays denominator cost; official deduplication is unknown.

### Why should losing support never improve this score?

Fix all claim boundaries, semantic judgments, duplicates and eligibility. For ordinary targets, removal of a support bit can only shrink the set of supported, reference-confirmed claim roots. It can only remove complete grounded recall alternatives. Neither denominator changes. The harmonic mean is monotone in both inputs for nonnegative scores. Relabeling IDs or reordering equivalent proofs preserves these sets. For partly verified samples, report both all-occurrence raw precision and the local adjusted view. As in B1, only supported members of fully grounded excluded-only groups can be neutralized, and D1 also blocks neutralization on a scored reverse link. Such a claim cannot earn numerator credit or be hidden when unsupported. CCA event identification stays separate.

### What was tested?

The frozen [E-05 hardware-independent counting audit](https://artifacts.internalmeta.com/a/1164405219567474) covers every one-to-three-unit, one-to-two-target nonredundant group structure, including empty families. On exactly those 416 graphs D1 additionally varies every independent binary reverse-match mask. The two domains therefore have different sample counts. D1: 24,824 states, 146,904 numeric evaluations across permutations, zero ID-dependent score changes; 36,972 one-bit support deletions, zero increases in GNP, GNR or GNF1. The output equals the independent closed-form fractions. These are software properties, not clinical accuracy estimates.

The test suite includes a separately authored set of nine test methods, API rejection cases, and fictional real-export file round trips. In particular it covers a mixed-support sentence, multiple proofs, order changes, an incomplete reference with a correct response component, repeats with different citations, a false or missing citation, label suppression, excluded-only facts, conflicts, missing answers and drifted requests. No old ballots were used to fill the missing precision direction. No new candidate performance is asserted.

### How is the candidate run?

Use new private directories and separate independent contexts. The administrator stores external digests. The local file adapter prepares requests and checks complete supplied judgments; it does not invoke readers, ensure reviewer independence or authorize release. Use two separate complete repetitions for any future qualification and retain both. Do not select by the larger score.

```sh
python -B -m scripts.directional_eval prepare --answers A --gold G --out NEW --judge TAG
# Give out only units.requests.jsonl. Collect {request_id,judgment} lines.
python -B -m scripts.directional_eval freeze --out NEW --pin MANIFEST_SHA --units U
# Distribute support, precision and recall requests separately. Collect all three.
python -B -m scripts.directional_eval score --out NEW --pin FREEZE_SHA --support S --precision P --recall R
python -B -m scripts.directional_properties
python -B -m unittest discover -s tests -p 'test_directional*.py'
```

`directional.lock` is a new diagnostic file with `admissible=false`, both evidence views, per-question numerator witnesses, complete hit groups and original ballots. It is not a `score.json` replacement. Before using it for a Writer decision, independently validate the gold boundaries, direction-specific semantics, repeated rankings, citation safety, duplicates, and real-text agreement. Keep the original [B1 decision](https://artifacts.internalmeta.com/a/2736933036724833) and withheld comparisons intact.
