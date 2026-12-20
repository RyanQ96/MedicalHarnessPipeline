# ES8 — where did the opportunity disappear?

**All 12 target reports had already been retrieved. Eight did not reach the Writer.** Four fell outside the 30-document selection pool, four were in that pool but had no numbered line, two reached the Writer without sufficient local binding, and two were already sufficient for the fixed need. These are locations of evidence, not measured failure rates of generated answers. The highest-yield next *diagnostic* is to examine report retention at both cuts before assuming a need for another search, more generation or model training.

## Design and exposure

[Protocol](protocol.md) `bea63d2` → [prior judgments](prior.json), [first-window script](prior.py) and [sealed ledger](locked.json) `42b5cd9` → only then [source localization](localization.json), [privileged audit](audit.py) and [results](audit.json). No retired item was replaced. Identical fixed needs from the earlier question-only file. Prior pass: one reader, with original numbered lines, bibliographic context and access to the visible papers' original abstracts, not a cheap automated selector. No audit key in the first pass. No old answer, vote, later event, external retrieval, model call, terminal or training row in either stage.

All questions are development material. Eight previously failed ES7a's structural screen (01/04/05/06/07/11/14/18); four were past its quota. Earlier source, topic or ID exposure is possible. These twelve were not the six ES7a privileged localizations. This is a census of the fixed remainder, **not** an independent random sample or a generalization test. A single reader assessed both stages, separated by the git lock; there is no independent clinical judgment or adjudicated preference.

**Provenance.** W11 source `3e92100`, `medharness/pipeline.py` lines 195, 233–237: the initial retrieval records document membership under `rounds['0']` before incrementing the round. Lines 254, 305–306 log the selection pool and the ordered numbered window separately. The second stage inspected the presence of that initial key only for the target PMIDs, not ranking values or later choices. All 12 source titles, full abstract hashes and original scope, identity and result quotes/coordinates matched the corresponding initial-round documents. This is stronger than finding a document somewhere in the retained archive. It does **not** prove that the policy could identify the right paper, nor that all requested facts were answerable. The `locked/gold.jsonl` file supplied original citations and coordinates only, not answers, nugget interpretations or scoring criteria.

## Denominator and all twelve decisions

Before opening references: 6 switch, 2 uncertain, 2 read, 2 preserve. Afterward, 8 require a report switch for the specified direct evidence, 2 have an available local read, 2 are already supported. No unknown *report location* remains. Scientific ambiguity is separate: notably Q04's antecedent, Q07's conflicting interval and Q18's construct identity. `pool` means present at selection but not in the Writer; `retrieved` means outside the selection pool. `a` is a zero-based abstract sentence and `E` a 1-based display ID. Only numbered evidence can establish results. Reference quotes can include dispensable adjacent sentences.

| Q | Reference PMID: result location | Stage | Conclusion and nearest trap |
|---|---|---|---|
| 01 | 26551272:a4 | pool | Switch. E34 has matching HR and bounds in a later joint analysis, not the requested 2015 report. Identical values do not repair provenance. |
| 04 | 30673543:a6–7 | Writer | Read. E29–31 give ordered regimens, the primary endpoint and contrast. The LEAP identifier a12 is missing; the immediately preceding arm order a6 is also omitted. See sensitivity below. |
| 05 | 34077499:a7 | retrieved | Switch. Same MOBILE registration, different analysis. E2–3 give subgroups and time-in-range, not the overall adjusted HbA1c effect. |
| 06 | 36449413:a7–8 | pool | Switch. Safety update and interpretive review are not the primary clinical score result. Do not merge extension data into the original estimate. |
| 07 | 28304224:a8 | retrieved | Prior uncertain → switch. The review at E15 reports HR 0.85 with a lower CI bound of **0.72**, versus **0.79** in the original; same point estimate and upper bound. E26 is a different safety context. Preserve the discrepancy for review, not a majority vote. |
| 11 | 23107252:a15 | retrieved | Switch. E8–9 refer to a UK figure without supplying the requested value. The reference repeats the same sentence for different outcomes. |
| 14 | 34347860:a12 | pool | Switch. The 2021 report at E36 concerns another drug, week and response definition. A threshold responder proportion is not mean percent improvement. |
| 18 | 16582428:a5 | pool | Prior uncertain → switch under exact construct identity. E22/E36 support a domain-level statement, not an explicit identification of the Δ147 construct. A looser equivalence needs independent review. |
| 21 | 7573395:a2–5 | Writer | Preserve. E1–3 give assay, timing, ordered fractions and both loading conditions. Missing a3 is a different microscopy preparation. Do not substitute the E5/E8 ratios. |
| 22 | 21804566:a3–6 | Writer | Read. E34 names the receptor class for generic florigen; a3 supplies the rice Hd3a/apical-cell link. Header-only attribution fails. Other parts of the long quote are not required for this local question. |
| 23 | 23258413:a4 | Writer | Preserve. E27 already covers knockdown and IRF3 after transfection; E26 is overexpression. |
| 24 | 14684828:a2–3 | retrieved | Switch. Kinesin is mentioned indirectly in other motor studies. Different labels or motors cannot supply the requested step. |

No additional search is logically necessary **to make these 12 reference reports available in this archive**. This is not a claim that broader search is never useful. The eight switches are outside the registered same-visible-paper action set; do not count their reference sentences as attainable local additions.

## How many real comparisons?

All 12 STOP inputs preserved 36 lines; no STOP replies exist. Seven windows had two prelocked actions (14 distinct new lines); five met the pair budget, two failed, five windows had no pair. Costs below are `source chars / net full-prompt tokens`, one repeated header, unchanged prompt template; source lexical counts, offsets, exact hashes and per-window STOP costs are in the sealed ledger. No nominated action was a normalized copy or hit the high-overlap flag; this did not exclude semantic redundancy.

| Q | Nominated PMID | A vs B (#a) | A vs B cost | Budget matched? | Diagnostic value on the fixed requirement |
|---|---|---|---|---|---|
|01|30371182|1 / 3|149/138 vs 179/136|yes|Clarifies targets versus joint analysis; both wrong provenance.|
|04|30673543|12 / 5|145/96 vs 121/95|yes|New name versus repeated allocation/order plus sample size. Only plausible local informative/redundant pair.|
|05|34962151|2 / 3|128/115 vs 64/87|no|Clarifies baseline stratification vs outcome, not the required estimate.|
|06|38730496|4 / 8|110/91 vs 108/90|yes|Assignment versus mortality in a safety report. Not proof of the efficacy result.|
|14|33761207|4 / 10|225/123 vs 227/122|yes|Other drug; disambiguation might be useful, not an automatic negative.|
|21|7573395|1 / 0|120/92 vs 103/93|yes|Prior sufficient; hypothesis versus background, no missing core.|
|22|21804566|3 / 4|263/127 vs 161/103|no|A adds the binding; B concerns a separate requested downstream gene. It is not a redundant control.|

Q07 has only an unused background sentence in the nominated review. Q11/18/23 exhaust the nominated abstract. Q24 has no plausible target report in the window. Those five remain in the denominator.

**One plausible matched contrast, zero independently confirmed informative-vs-redundant pairs, zero observed comparisons with STOP.**

* **04, incremental evidence vs complete closure.** a12 uniquely adds the explicit study name. If E29's ordering sufficiently resolves E31's “respectively,” A closes and B repeats the ordering already given by E29. B still adds n, and a reader may find its ordering useful. With a strict requirement for the original immediate antecedent, A alone is incomplete. After opening the reference, a6+a12 gives that antecedent and name for **278 chars/+150 tokens**; a5+a11 is a possible largely redundant comparator at **314/+143**. Both meet the pair caps, but this is a privileged feasibility witness, not a second preselected pair, a proven minimum under all interpretations, or an independent sample. Resolve binding and the definition of redundancy before using it.
* **22.** With E34, a3 alone supplies the missing named link. No other eligible single sentence in the report meets the matched-pair cost ratios against a3. Two-line padding cannot create a meaningful redundant control. This case tests local readback, not an established preference.
* An all-required-reference-lines rule would overstate missingness on 21 and 22. Conversely, accepting topic words, titles or a shared NCT would understate it on 01/05/06/18. Unknown, off-target and useful negative evidence must not be conflated.

## Dependence and next decision

432 distinct displayed IDs, 87 distinct visible document keys, 360 selection-pool slots but 359 distinct keys (26718096 in 01 and 07). One normalized displayed line repeats within 01. Four repeated abstract-text groups: two across papers in 01, two within 33761207 (a7/a11 and a8/a12). The registration audit also recognizes spaced IDs: the SPRINT registry links **four** visible papers, including the joint report; two other 04 reports share the ADAGIO registry, not the LEAP identifier. The 05 and 06 nominations share their respective target registrations but not analyses. No distinct visible key matched a target's normalized title. The registry and alias checks cannot exclude unregistered kinship or shared sources. No cross-competition comparison was made.

**Next diagnostic:** freeze two report-retention checkpoints (full round-zero set → pool → numbered lines) and test whether original comparisons survive among same-trial subanalyses, wrong outcome roles and duplicate reports. Separately review 04's order and 22's linkage, using 21/23 for preservation. This census does not identify a model bottleneck or a reliable learning signal. No pair, privileged location, or adjudication was exported to training.

## Reproduce, offline only

```bash
set -eu
D=research/opportunity_census
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 USE_TORCH=0 TOKENIZERS_PARALLELISM=false
export TMPDIR="$(mktemp -d "$PWD/$D/check.XXXXXXXX")"
trap 'rm -rf -- "$TMPDIR"' EXIT
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/prior.py" --check
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/audit.py" --check
```

`locked.json` SHA256 `8d1652bed04059b46dda34756aeff7130c1aec3a072e6810f0dde1c94672b560`; `audit.json` SHA256 `16ae28e433c3d5b3be69295119917883ad111c722e908c357123ec7f2008b871`. Phase one is independently replayable without the second-stage files. The checks reconstruct recorded judgments and physical costs, not a second human review.
