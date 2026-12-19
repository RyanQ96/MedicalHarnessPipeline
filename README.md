# MedHarness: evidence-synthesis harness for NIH SPARK PubMed/PMC Task 2

**[Context](docs/README.md)** · **[Questions, answers & references](docs/questions/README.md)** · [English interactive dashboard](docs/dashboard/index.html) · [Expert review](docs/calibration/README.md)

## Context

SPARK Task 2 asks for a synthesis of biomedical papers with evidence for each sentence. MedHarness studies how to preserve the population, comparison and outcome that make each finding meaningful. The [reading library](docs/questions/README.md) identifies the six SPARK examples and 152 team-authored questions separately. It labels the experiment behind each generated answer. The [W19 and W19B verification studies](docs/results/2026-12-19-w19.md) add two separate panels of six fixed-claim questions each. They stay outside the 158 end-to-end questions.

Download the raw [HTML dashboard](docs/dashboard/index.html) to use the interactive tabs offline. See the [W18 comparison](docs/results/2026-12-19-w18.md) of one and three drafts on the W17 questions. For independent review, distribute only the assigned [W17 form](docs/w17_review/review.html), [W18 supplement](docs/w18_review/review.html) or [optional W19 single citation check](docs/w19_review/review.html). The [standalone reading copy](docs/questions/reading.html) shows reference answers for discussion after independent review.

A competition system and a research framework built on the same code. It answers open-ended
biomedical questions with sentence-level citations and verbatim evidence excerpts from the
challenge corpus. Every decision is logged, so the harness also produces the traces and
counterfactual branch data that the research plan needs
([`docs/SPARK_v02.md`](docs/SPARK_v02.md), *Learning the Value of Evidence for Scientific Synthesis*).
Rules digest and verified data facts: [`docs/rules.md`](docs/rules.md). Iteration log:
[`docs/results/`](docs/results/). Current plan (Phase 1, frozen models, Harness + RSI):
[`docs/plan/2026-12-16-phase1-harness-rsi.md`](docs/plan/2026-12-16-phase1-harness-rsi.md).

The opt-in [W6 configuration](configs/w6_claims.toml) extracts result-level evidence,
normalizes age bounds, and checks each claim against its own cited paper. W4 remains
the comparison baseline. See the [paired replay and Demo results](docs/results/2026-12-17-w6-claims.md)
for costs, false negatives and reproduction commands.

## Pipeline (one question)

```
plan (LLM: facets, 3-5 queries, time limit)
  -> retrieve: BM25 over 39.2M PubMed titles/abstracts + 22.5M PMC full-text passages; RRF over each
     (query, index) ranking, scores kept per retrieval round
  -> select: candidate pool = initial round's top 30 + each action round's top 8; sentence-level
     evidence spans (lexical scoring x within-round article prior, per-article cap)
  -> compose (LLM, JSON-schema constrained): sentences that cite span IDs
  -> [policy: candidate actions -> choose -> execute -> select -> compose]*   (S1/S2)
  -> verify (optional LLM support check) -> export (official JSONL, verbatim excerpts)
```

| Plan component (SPARK_v02) | Module |
|---|---|
| Corpus / immutable source layer, eligibility | `medharness/corpus.py`, `scripts/download_*.py` |
| Sparse retrieval, intra-document retrieval | `medharness/index.py` (tantivy BM25; the index is also the doc store) |
| Question plan, candidate generation, reading, writing, repair | `medharness/pipeline.py`, `medharness/prompts.py` |
| Action menu, S1 fixed policy, S2 hook, counterfactual branch rollouts | `medharness/policy.py` |
| Export + structural checks (sample-submission shape) | `medharness/export.py`, `medharness/pilot.py` (vendored SPARK pilot) |
| Proxy evaluation (GNP/GNR/GNF1, CCA, T2QS sweep), run comparison | `medharness/evaluate.py` |
| Traces, run manifests (config, git commit, index builds, costs) | `runs/<name>/` (`medharness/cli.py`) |

Systems: **S0** = `configs/s0.toml` (no actions). **S1** = `configs/s1.toml` (fixed priority:
missing facet, then full-text reread of a cited article, then counterevidence, then stop).
**S2** = a learned policy registered in `policy.POLICIES`, which reuses S1's candidates and
executor and changes only the ranking and stopping decision.

## Quickstart

```sh
# env: Python >= 3.11; tantivy is the only dependency of the harness itself
python -m venv .venv && .venv/bin/pip install -e .

# data (about 120 GB raw + 25 GB parsed + about 60 GB indexes)
python scripts/download_pubmed.py                # 1,306 shards, md5 verified, SHA-256 manifest
cp /path/to/Challenge_PMCIDs.txt data/raw/
python scripts/download_pmc.py                   # PMC Cloud Service (AWS), md5 verified
medharness corpus pubmed && medharness corpus pmc
medharness index pubmed && medharness index pmc

# models (SGLang, OpenAI-compatible, localhost only)
CONDA_ENV=sglang scripts/serve_sglang.sh Qwen/Qwen3-0.6B 30000 0 0.15 --disable-flashinfer-autotune
CONDA_ENV=sglang scripts/serve_sglang.sh Qwen/Qwen3-30B-A3B-Instruct-2507 30001 0 0.7 \
    --disable-flashinfer-autotune --moe-runner-backend triton --context-length 32768   # judge

# run -> score -> compare
medharness run --config configs/s0.toml --questions eval/demo_questions.jsonl --out runs/s0
medharness score runs/s0                         # judge: configs/judge.toml, gold: eval/demo_gold.jsonl
medharness compare runs/s0 runs/s1               # per-question T2QS proxy + paired bootstrap CI
medharness recall runs/s1                        # where gold articles are lost; do actions bring new evidence
medharness branch --config configs/s1.toml --questions eval/demo_questions.jsonl --qids PMT2_4
medharness audit runs/s0/answers.jsonl           # structural pre-submission checks
medharness search "lung macrophage markers" --pmc
```

Without network access to the cubin CDN, SGLang on B200 needs `--disable-flashinfer-autotune`
(otherwise the first start spends a long time autotuning) and `--moe-runner-backend triton` for
MoE models. The conda env must be activated (`CONDA_ENV=...`) so that the JIT kernels find nvcc
and libcudart.

## Iterating

1. Change one thing (a prompt in `prompts.py`, a parameter in a config that `extends` another,
   or code) and run it as a new named run.
2. `medharness score` runs the fixed judge against the gold nuggets. The judge caches by answer,
   gold, judge model and prompt hash, so re-scoring is cheap and changing a judge prompt
   invalidates the cache.
3. `medharness compare` reports per-question deltas with a bootstrap CI. `medharness recall` shows
   at which stage each gold article is lost (initial ranking, candidate pool, writer evidence,
   citation) and whether each action put new evidence in front of the writer; the traces in
   `runs/<run>/traces/` have the full detail.
4. `medharness branch` executes STOP and every candidate action from the same checkpoint,
   scores each branch, and writes `branches.jsonl` + `gains.json` (pilot format). These are the
   action-value labels for S2.

**Scores are local proxies.** The gold in `eval/demo_gold.jsonl` was adjudicated from the 6
official demo answers. The judge is an open-weight LLM. Neither is the official evaluator.

## Frozen-model evaluation pilot

[W0 results and limitations](docs/results/2026-12-16-w0-pilot.md) cover the first three development
questions and a small blinded review. The default scorer remains v1. Opt in to v2 with the same
local model endpoint. Each run keeps the v2 cache in `judge_v2/` and writes `score_v2.md` and
`score_v2.json` alongside the existing scores. V2 checks every (claim, fact) pair, so allow more
judge calls. A strict proxy score is currently unsuitable for automatically selecting RSI changes.

```sh
# Diagnostic cases and synthetic round trip of the source-backed pilot facts
medharness judge-check --control-gold eval/dev_pilot_gold.jsonl
medharness score runs/s0-q35-iter3 --judge configs/judge_v2.toml
medharness score runs/s1-q35-iter3 --judge configs/judge_v2.toml
medharness compare --v2 runs/s0-q35-iter3 runs/s1-q35-iter3

# Use a new directory for every review batch. Only review.jsonl is blinded.
medharness review runs/s0-q35-iter3 runs/s1-q35-iter3 --pair-v1 configs/judge.toml --out data/w0/batch01
medharness memory runs/s1-q35-iter3 --out data/w0/history.jsonl

# Three independent topics for development. The seed reviews remain searchable.
medharness run --config configs/s0_q35.toml --questions eval/dev_pilot_questions.jsonl --out data/w0/dev
medharness score data/w0/dev --judge configs/judge_v2.toml --gold eval/dev_pilot_gold.jsonl
medharness recall data/w0/dev --gold eval/dev_pilot_gold.jsonl
```

`--pair-v1` runs the old matching and support prompts on the new findings, without modifying v1.
Omit the flag for offline sampling of existing judgments. Only exact text aligned within the
same sentence is comparable. Each review task asks whether a claim entails the **whole** reference
fact (`match`) or whether its submitted excerpts jointly support the **whole** claim (`support`).
Use true, false or null for abstention. Keep `private_key.jsonl` separate. These targeted cases
are for diagnosing failures. Formal calibration needs an independent sample.

## Frozen competition pilot

The [paired development report](docs/results/2026-12-16-w1-competition.md) compares retrieval,
selection, writing and extraction. The opt-in candidate is `configs/s0_q35_guarded.toml`.
Both servers still run locally on ports 30002 (writer) and 30001 (judge). Keep the original S0
as the control. Prepare the reranker **before** disabling network access.

```bash
HF_HUB_DISABLE_XET=1 hf download ncbi/MedCPT-Cross-Encoder \
    --revision 71caf65d4927987813984f54c284405a13fcca49 --local-dir data/models/medcpt
echo '61d5ccd48869e03500544525fc231641d7daa9ba267b202c82724750038dc1e0  data/models/medcpt/pytorch_model.bin' | sha256sum -c -
# Choose an idle device for the encoder. The writer and judge own separate devices.
CUDA_VISIBLE_DEVICES=2 RAYON_NUM_THREADS=8 OMP_NUM_THREADS=4 \
    PYTHONPATH="$PWD/.venv/lib/python3.12/site-packages" PYTHON="$HOME/.conda/envs/sglang/bin/python" \
    scripts/run_competition_pilot.sh data/pilot-run1
```

The example uses Tantivy from the local venv with the sglang environment's Torch 2.14.1+cu130
and Transformers 5.19.0. A single Python environment with all three also works. The reranker is
loaded locally with `weights_only=True`. Its model card declares public domain under `other` and
the upstream LICENSE file is empty. Verify redistribution terms before bundling. No weights are
committed. To test another variant on the same plans use `run --plans-from <base>/plans.jsonl`.
Replay omits the original planning call from cost accounting. Never compare this latency directly
to a complete run. `diagnose RUN --gold GOLD` reads cached v2 judgments and traces after scoring.
It checks the specific source excerpts separately from semantic coverage. Missing or alternative
evidence may still support a correct answer. A recheck or interval flag requires inspection.

## Frozen multi-source experiments

The [W2 report](docs/results/2026-12-16-w2-acquisition.md) compares second-pass retrieval,
full rewriting and edits on the same evidence. All W2 configurations are opt-in.
Prepare the W1 cross-encoder and the two frozen servers as above. Build the dense index
once in a new directory. It uses titles and abstracts linked to the challenge's PMC list.
The default builder without `--pmc` samples one PubMed shard in every hundred for timing.

```bash
export PYTHONPATH="$PWD:$PWD/.venv/lib/python3.12/site-packages"
export CUDA_VISIBLE_DEVICES=2 RAYON_NUM_THREADS=8 OMP_NUM_THREADS=4
python="$HOME/.conda/envs/sglang/bin/python"
HF_HUB_DISABLE_XET=1 "$python" -m medharness.dense --download-models
export HF_HUB_OFFLINE=1
"$python" -m medharness.dense --pmc --out data/w2/dense-pmc
```

Use a fresh output directory. The paired driver verifies each exported checkpoint and
runs both writers with the same selected passages. The optional check replays exactly
the proposed edits. Register the draft judgments first to keep identical submissions
scored identically across arms. Keep a separate shared directory for a noise study.

```bash
set -e
out=data/w2-repro
mkdir "$out"
gold=eval/dev_multisource_gold.jsonl
"$python" -m medharness run --config configs/s0_q35_guarded.toml \
    --questions eval/dev_multisource_questions.jsonl --out "$out/draft"
"$python" scripts/paired_expansion.py --drafts "$out/draft" \
    --config configs/w2_hybrid.toml --out "$out/hybrid"
"$python" scripts/replay_edits.py "$out/hybrid/incremental" --out "$out/hybrid/checked"
for run in "$out/draft" "$out/hybrid/"{rewrite,incremental,checked}; do
    "$python" -m medharness score "$run" --judge configs/judge_v2.toml \
        --gold "$gold" --shared-judgments "$out/canonical"
    "$python" -m medharness diagnose "$run" --gold "$gold" > "$run/diagnose.jsonl"
done
"$python" -m medharness compare --v2 --w 1 "$out/draft" "$out/hybrid/"{rewrite,incremental,checked}
"$python" scripts/summarize_acquisition.py "$out/hybrid" --gold "$gold"
```

For the 18 prior questions, give `paired_expansion.py` both W1 checkpoint directories
under `--drafts`, for example `data/pilot-run1/paired data/pilot-run1/mechanism/paired`.
Concatenate `data/pilot-run1/gold.jsonl` and `eval/dev_mechanism_gold.jsonl` for scoring.
Use `configs/w2_expansion.toml` for lexical search, then pass its `--leads PATH/leads.jsonl`
to the hybrid and study runs. Give the summarizer `--lead-source PATH` to count the replayed
call. The retrieval budgets differ across first and second passes. For one complete run
from questions, use `medharness run --config configs/w2_checked.toml`. For single-pass
ablations on the same plans use `--plans-from "$out/draft/plans.jsonl"` with
`s0_q35_complementary.toml`, `w2_dense_first.toml` or `w2_trials.toml` under `configs/`.

The blinded agreement audit uses cached W1 judgments and the local writer as a second
reader. Keep the key and model judgments separate from any reviewer-facing sample.
The eight targeted items are for diagnosis only. For sampling alone add `--prepare-only`.

```bash
pilot=data/pilot-run1
"$python" scripts/calibrate_judge.py --out "$out/calibration" \
    --runs "$pilot/"{base,paired,mechanism/base,mechanism/paired} \
    --gold "$pilot/gold.jsonl" eval/dev_mechanism_gold.jsonl
```

## Frozen study reading and adaptive revision

The [W3 report](docs/results/2026-12-16-w3-studies.md) compares reading extra studies with
[study links](docs/results/2026-12-16-w3-memory.md) against checking the two existing W2 answers.
Start the two W1 servers and the separate local verifier in the
[cross-family audit](docs/results/2026-12-16-w3-judge.md). Use the W2 models, indexes and
Python environment above. On this machine the verifier used GPU 2, so use another idle
device, e.g. `export CUDA_VISIBLE_DEVICES=1`, for MedCPT.

- `configs/w3_light.toml` checks the draft and a W2 rewrite sentence by sentence.
- `configs/w3_adaptive.toml` reads up to 12 studies before composing the alternative.
- `configs/w3_registry.toml` also looks up named randomized trials via registration
  numbers found in the local snapshot. This experiment has a single post hoc regression case.

All three use `python -m medharness run --config CONFIG --questions QUESTIONS --out NEW_DIR`.
For a paired comparison with W2, reuse its draft and hybrid outputs from the previous section.
Run from the repository root. Generation receives no gold file.

```bash
w2=data/w2-repro
w3=data/w3-repro
mkdir "$w3"
paired=("$python" scripts/paired_studies.py --pair "$w2/draft" "$w2/hybrid/rewrite")
"${paired[@]}" --without-reader --config configs/w3_light.toml --out "$w3/light"
"${paired[@]}" --bank "$w3/bank" --proposal-only --out "$w3/proposal"
"${paired[@]}" --bank "$w3/bank" --from-proposal "$w3/proposal" --out "$w3/adaptive"
gold=eval/dev_multisource_gold.jsonl
for run in "$w3/"{light,proposal,adaptive}; do
    "$python" -m medharness score "$run" --gold "$gold" --judge configs/judge_v2.toml \
        --shared-judgments "$w2/canonical"
    "$python" -m medharness diagnose "$run" --gold "$gold" > "$run/diagnose.jsonl"
done
"$python" -m medharness compare --v2 --w 1 "$w2/draft" "$w2/hybrid/rewrite" "$w3/"{light,proposal,adaptive}
```

For the four W3 questions use `eval/dev_linked_questions.jsonl` at W2 generation time,
`eval/dev_linked_gold.jsonl` at both scoring steps and fresh directories. A single
`--pair` contains one draft directory and the corresponding hybrid directory. The script
rewinds to the second selection before invoking the study reader. It can accept multiple
pairs with disjoint IDs. For the original 18, concatenate the W1 guarded answers and
combine their question-specific traces before pairing with a single W2 run. Keep the
same draft and study cache for both W3 passes. Replay the exact proposed sentences
with `--from-proposal`. For a new experiment use a new bank and output directories.

## Clinical and experimental evidence selection

The [W4 report](docs/results/2026-12-16-w4-focus.md) separates paired replay from a
fresh retrieval run. Use the W3 servers, the W2 indexes and the same Python environment
as above. To replay a saved search plan, add `--plans-from data/w4/plan-demo.jsonl`
to the run command with the six original plans. Without this flag the model plans anew.

```bash
"$python" -m medharness run --config configs/w4_focus.toml \
    --questions eval/demo_questions.jsonl --out data/w4-repro
"$python" -m medharness score data/w4-repro --judge configs/judge_v2.toml
"$python" scripts/demo_funnel.py data/w4-repro
"$python" -m scripts.audit_disagreements --run data/w4-repro
```

For a paired replay, use saved W2 drafts, hybrid rewrites and traces. These examples
use the original experiment directories. For just the Demo, keep only the first
`--pair`, add `--questions eval/demo_questions.jsonl` and score with the default
Judge v2 reference file. For all 26 questions the three pairs must have disjoint IDs.

```bash
"$python" scripts/paired_focus.py --pair data/w2/draft data/w2/hybrid/rewrite \
    --pair data/w2/new/baseline data/w2/new/hybrid/rewrite \
    --pair data/w3/fresh/draft data/w3/fresh/hybrid/rewrite --out data/w4-paired
cat data/w2/gold.jsonl eval/dev_multisource_gold.jsonl eval/dev_linked_gold.jsonl \
    > data/w4-paired/gold.jsonl
"$python" -m medharness score data/w4-paired --judge configs/judge_v2.toml \
    --gold data/w4-paired/gold.jsonl
```

Only scoring and diagnostics use reference data. See the [source audit](docs/results/2026-12-16-w4-funnel.md),
[disagreement review](docs/results/2026-12-16-w4-judge.md) and
[trial registry experiment](docs/results/2026-12-16-w4-links.md).
`configs/w4_review.toml` enables the exploratory mortality check prompted by a single
regression. Keep its results separate from the main comparison.

## Judge calibration and draft preservation

The [W4.5 report](docs/results/2026-12-16-w45-calibration.md) documents model revisions,
runtime compatibility, token budgets, controls and known biases. These opt-in diagnostics
leave the original scorer intact. Use a local SGLang endpoint whose snapshot directory
is named by its commit hash. See the report for the FP8 text-only setup.

```bash
set -e
py=.venv/bin/python
arm=data/w45/q4-high
review=("$py" -m scripts.benchmark_judges --port 30454 --model Qwen/Qwen4-35B-A3B-FP8 \
    --revision 96ea0a8503cae69ab63ba4710bce595e50d2998e --effort high)
"${review[@]}" --pairs eval/judge_contrasts.jsonl --out "$arm/stress.jsonl"
"${review[@]}" --pairs data/w2/calibration/blind.jsonl --out "$arm/blind.jsonl"
base=data/w4/v12
"${review[@]}" --answers "$base/answers.jsonl" --fixed-v2 "$base/judge_v2" --out "$arm/fixed.jsonl"
"${review[@]}" --answers "$base/answers.jsonl" --out "$arm/demo.jsonl"
"${review[@]}" --answers "$base/answers.jsonl" --recheck "$arm/demo.jsonl" --out "$arm/demo-check.jsonl"
```

Change arm directory for every model or reasoning setting. Fixed v2 replays per-claim
grounding and matching. Count distinct matched facts with support within each question.
The two context passes use one row per reference. They only estimate coverage. Inspect
the recheck summary for losses from citation support, imperfect quotes and semantic vetoes.
Resume incomplete jobs with the same commands. Count missing items separately.

For the 20 sourced development questions, run the controls builder once. The combined
gold file contains all 26 questions as in the W4 paired replay. The builder uses only
questions with a source excerpt for every fact. IDs encode the condition for analysis
and are never sent to the model.

```bash
controls=data/w45/controls
"$py" -m scripts.coverage_controls --gold data/w4/gold.jsonl --out "$controls"
ctrl=("${review[@]}" --answers "$controls/answers.jsonl" --gold "$controls/gold.jsonl")
"${ctrl[@]}" --out "$arm/controls.jsonl"
"${ctrl[@]}" --recheck "$arm/controls.jsonl" --out "$arm/controls-check.jsonl"
```

For the targeted panel, prepare the three historical review arms q3-off, q4-off and
q4-high first. Keep the mapping and predictions private. The panel command deliberately
checks the archived W4 answers because its six selected cases use exact sentence positions.
Use the HTML alone for review. The reviewer can export JSONL to resume later.

```bash
panel=data/w45/panel
"$py" -m scripts.calibration_panel --prepare --panel "$panel"
"$py" scripts/blind_calibration.py --input "$panel/blind.jsonl" --out "$panel/review.html"
"${review[@]}" --pairs "$panel/blind.jsonl" --out "$arm/panel.jsonl"
"$py" -m scripts.calibration_panel --panel "$panel" --review returned.jsonl \
    --prediction "q4-high=$arm/panel.jsonl"
```

To replay the optional W5 draft preservation rule on a completed W4 Focus run, use
`"$py" -m scripts.replay_preservation data/w4/v12 --out data/w5-preserve`. Keep its
source directory because unchanged traces are linked. Score both arms with the same
v2 endpoint and the same `--shared-judgments` directory. For fresh runs the option
is in `configs/w5_preserve.toml`. W4 remains the baseline.

## Layout

```
configs/   run configs (TOML, `extends` for inheritance) and the judge config
docs/      SPARK_v02.md (research plan), rules.md (competition digest), plan/ (engineering plans),
           notes/ (research discussions), results/ (iteration reports)
eval/      demo_questions.jsonl, demo_gold.jsonl (internal proxy gold)
medharness/ package    scripts/ data + serving helpers    tests/ unit tests (python -m unittest)
data/      raw, parsed corpus, indexes, logs (gitignored)    runs/ outputs (gitignored, see below)
```

`runs/` is gitignored, but the pre-commit hook `scripts/git-hooks/pre-commit` force-adds the newest 5 runs (by
start time in `manifest.json`) to every commit and untracks older ones, which stay on disk and in git history.
Enable it once per clone with `git config core.hooksPath scripts/git-hooks`; change the count with
`MEDHARNESS_KEEP_RUNS=N`, or skip it for one commit with `git commit --no-verify`.
