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
