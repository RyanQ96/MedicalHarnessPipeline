# MedHarness: evidence-synthesis harness for NIH SPARK PubMed/PMC Task 2

A competition system and a research framework built on the same code. It answers open-ended
biomedical questions with sentence-level citations and verbatim evidence excerpts from the
challenge corpus. Every decision is logged, so the harness also produces the traces and
counterfactual branch data that the research plan needs
([`docs/SPARK_v02.md`](docs/SPARK_v02.md), *Learning the Value of Evidence for Scientific Synthesis*).
Rules digest and verified data facts: [`docs/rules.md`](docs/rules.md). Iteration log:
[`docs/results/`](docs/results/). Current plan (Phase 1, frozen models, Harness + RSI):
[`docs/plan/2026-12-16-phase1-harness-rsi.md`](docs/plan/2026-12-16-phase1-harness-rsi.md).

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
