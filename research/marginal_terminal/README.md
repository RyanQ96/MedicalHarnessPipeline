# ES7a — a reproducible intervention, not yet a positive opportunity panel

**Six structurally valid triples; zero terminal outcomes. Hold the 18-call pilot for now.** The original evidence can be preserved. The harder problem is that a lexically relevant report need not contain a useful intervention for the fixed scientific requirement. No eligibility rule or chosen line was changed after inspection. This is an archived **first Writer** experiment, not a replay of retrieval, additional searches, verification or the full pipeline.

[Protocol](protocol.md) · [question-only targets](targets.json) · [input contract](interface.md) at `650d67a`; [selection and rendering](prepare.py) at `30a9352` before sampling. [Private audit ledger](panel.json) and [input-only requests](requests.jsonl) are separate. For any future authorized execution only the `body` of each row is sent. The grader must not receive action labels during its initial judgments, and the writer must never receive the ledger, reference, labels or a generated answer.

## First pass, without reading old answers

All 24 W11 D prefixes authenticated and reconstructed. Six ES6 question IDs were excluded. Of the remaining 18, 14 were screened before the six-case cap; Q21–24 were not screened. Eight had no eligible report (01/04/05/06/07/11/14/18). The 81 sequential paper checks until selection or exhaustion were: 15 year exclusions, 17 review types, 33 missing lexical identity, 4 missing topic anchor, 3 fewer than two new lines, 3 no allowed pair, 6 accepted. This is not an exhaustive estimate of document or question yield.

| Q | Selected PMID | Anchor → A/B (#a) | A/B source chars | A/B lexical units | STOP prompt tokens | Δ A/B prompt tokens | Δ A/B message chars |
|---|---|---|---:|---:|---:|---:|---:|
|02|27190355|2 → 4/1|149/131|30/25|3707|124/113|448/430|
|08|40426163|10 → 5/4|200/201|28/35|3349|91/106|443/444|
|09|38477986|11 → 9/7|211/180|50/51|3003|115/126|411/380|
|17|16406070|1 → 7/4|90/75|16/15|2841|89/94|339/324|
|19|30542318|0 → 14/4|198/163|36/32|3531|105/96|372/337|
|20|19276207|0 → 6/1|129/143|25/25|2954|97/102|361/375|

* 6 × 36 ordered E IDs, 216 distinct source IDs, 55 distinct visible document keys. No exact normalized base-line repeats between selected windows, no selected additions found as prior lines in any of the 24 first windows, no selected target family in another such window, no detected ES4/5/6 family overlap. Only Q09's action paper has an extracted NCT ID (`NCT04144738`). These are **six distinct bibliographic clusters**, not six independently confirmed primary trials. Multiple papers within a window can still discuss the same trial. Registry gaps, aliases, non-trial experiments, semantic reuse and live-panel overlap cannot be ruled out by these checks.
* STOP prompt counts equal historical single-call usage on all 14 screened questions. [Post-selection parity check](parity.py) independently uses the SHA-pinned W11 formatting code up to, but not including, any call or I/O, and matches all 18 bodies, including property order. It uses the same authenticated projection, not independent historical wire logs. The local Qwen tokenizer estimates 59,413 prompt tokens across the entire proposed batch, including 1,258 incremental tokens. No generated tokens or measured latency. All six A/B pairs differ in token cost despite common caps.
* All twelve interventions append E37 and repeat the paper header once (1→2). Of 4,664 extra message characters, 1,870 are source text and **2,794 (60%)** are header, position marker and spacing. The appended position, header repetition, token load and expanded legal ID set are inseparable from the intervention vs STOP. A/B share the format, not exact cost. The archive records the initial ordered IDs and facets; the source documents come from the retained trace, checked against those IDs, first-round membership and historical formatting. This cannot prove byte equality to an unlogged transport or identify an isolated evidence-content effect.

## Post-lock source sanity check, not eligibility or reward

A single researcher inspected the chosen lines against the fixed needs after sealing the sample. No new factual verdicts, substitutes, ranks or terminal labels. No addition visibly supplies the complete requested result on its own. Examples of why a positive contrast is uncertain:

* **02** E27 already gives a qualitative TEMPO statement; the additions concern urinary MCP-1, not annual kidney volume by arm. **08** E10 already distinguishes the standard-arm secondary cohort. Both additions concern fluid trajectories, not the requested strategy comparison. This is exactly where a second mention could prevent a misbinding or cause one.
* **09** E17 already gives the qualitative comparison. A provides comparison tests; B's estimate is for precancerous lesions rather than the locked cancer sensitivity. It could answer another part of the full question; changing the denominator to reward that after inspection is not allowed.
* **17** E32 already names R54. The additions concern a recognition theory and a residue combination, not the substitution experiment. **19** the title and A describe a primate toxin intervention, not the mouse knockout. **20** the additions concern binding motifs or target genes, not the CAI-1 concentration contrast.

This does **not** show zero marginal utility. A line might disambiguate a prior result, correct an error, distract the writer or have no effect. The writer's behavior and the complete prior entailments were not scored. If run as-is, call this a distraction/refutation and retention diagnostic, **not** a prevalidated positive recovery set. Before any run require separate concurrent-panel clearance, frozen independent references and scope, context headroom and runtime lock. For a positive-opportunity study one would need a different, prospectively registered panel with independent checks of missing prerequisites and outcome-independent action construction; do not swap items in this one.

## Reproduce offline from this worktree

```bash
set -eu
D=research/marginal_terminal
W=/home/qiurui96/MedicalHarness/data/w11
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 USE_TORCH=0 TOKENIZERS_PARALLELISM=false
export TMPDIR="$(mktemp -d "$PWD/$D/check.XXXXXXXX")"
trap 'rm -rf -- "$TMPDIR"' EXIT
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/prepare.py" "$W" --check
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/parity.py" "$W"
```

`--check` reuses the sealed random salt. The offline tokenizer was available; no unmeasured fallback was needed. Use the existing hashes rather than resampling. SHA256: `panel.json` `52b93f343c71fcedc57ce06020b2d9d32ddbe2b20e19caec1de07f0221c847f1`; `requests.jsonl` `e03eddbc34921f473141d3f6a34fce0020eb83414a72502eca5fadf9cf8f447f`.
