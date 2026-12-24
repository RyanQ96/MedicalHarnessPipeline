# Fast v1, local CPU handoff

The implementation is a22b9da45d8d150d1dc811b5c8909bb1b8b73d45 on 6b5c4c1. It is opt-in. Existing configuration files, model servers, and published answers are unchanged. The new path goes from question to the standard sentence and article export. It does not load a saved plan, an earlier answer, a reference answer, or a vote.

## Run interface for the deployment owner

In a deployment config extending `configs/fast_v1.toml`, point `paths.pubmed_index` and `paths.pmc_index` at the local Tantivy snapshots. Set `rerank.path`, `dense.path`, `dense.query_model`, both device fields, and `llm.base_url` to the assigned local deployment. The test worktree has no asset mounts. The relative paths in the sample resolve from the process working directory. The existing PMC loader requires meta.json. Verify the PMC index is actually present. Use Python 3.11+, tantivy, jsonschema and the existing MedCPT dependencies. The configured engines and indices are required only for an authorized live run.

```sh
python -m medharness run --config "$DEPLOYED_CONFIG" --questions "$QUESTIONS" --out "$NEW_OUTPUT"
```

```python
from medharness.cli import load_config
from medharness.pipeline import Harness
from medharness import export

cfg = load_config(deployed_config)
h = Harness(cfg)                         # one shared instance per worker pool
s = h.run(qid, question)                 # new question-local state
row = export.render(s, cfg["team_id"], cfg["submission_id"], **cfg["export"])
summary = s.events[-1]                   # fast_summary
```

For an external single-send transport pass `fast_backend=send` to run. The synchronous function `send(stage, raw_bytes)` receives a Chat Completions request and returns a dict with prompt and completion token counts, finish and the parsed public JSON value. Use the exact byte payload. The caller owns endpoint identity, per-request logs before sending, refusal and duplicate-key checks, failure handling and process-level supervision. Never retry a request if the outcome is unknown. The built-in loopback implementation uses full_writer._local with one POST and no retry. The app trace is an end-of-question record, not a durable pre-send ledger.

## Budget

| Stage | Max completion tokens | Work |
|---|---:|---|
| plan | 288 | Search facets and initial queries |
| screen | 224 | Select up to seven reports from the metadata menu |
| read | 1,088 | Up to eight single-report observations and at most one explicit search gap |
| supplement | 640 | Conditional extra search and one read of up to two observations |
| write | 832 | One coherent answer with ordered unit IDs |
| local | 320 | Check each sentence and distinct linked stand-alone alternatives |
| whole | 192 | Check the assembled answer and safety of any remainder |

The six routine calls reserve 2,944 tokens. A specific linked missing requirement or conflicting observations with distinct non-overlapping result lines can buy one extra retrieval and read. The limit is seven calls and 3,584 tokens, including attempted calls that fail or truncate. A completed trajectory has at most two retrieval rounds. The first uses the existing PubMed and PMC search, fusion and MedCPT reranking. The conditional round also uses the configured dense index. The normal path does not execute separate per-paper reader, study, verification, policy, reread or complete loops. The response templates are constrained with dynamic IDs. The server must enforce the 32,768-token context. The client checks UTF-8 message bytes with 2,048 headroom and checks the actual metered prompt plus the stage cap again. Oversize inputs stop. The byte guard is a conservative estimate, not a tokenizer measurement.

By default all stages use Qwen3.5-35B-A3B without thinking. Set `fast.admission = "gpt"` with a valid `verifier.base_url` to switch just Local and Whole to GPT-OSS-20B low. Their stage caps include reasoning. Truncation may be severe under this setting. Freeze and validate the common generation prefix before a paired comparison. The prompts and schemas for the same Local input are equal. A different retained set requires its own Whole. No independence is implied by checking two cases in one call or by self-verification.

## What can survive a rejection

The reader supplies one outcome, comparison, result line IDs, and contextual line IDs for one report per observation. The Writer can cite one to four observations per sentence. Evidence is the ordered union of exactly those bindings. The publication year, author clues, question and preview cannot supply scientific facts. The existing static checks precede semantic checks. Local sees a shared dictionary with explicit per-case edges, including for every separately proposed replacement. A rejected composite can return a supported atom only from its own links, at that position, if it is not already used by an accepted sentence. An identical text and binding does not get another vote. Malformed or truncated writing falls back to the atoms as proposals only. Whole sees the actual selected sequence and only its cited lines. Any unsafe remainder or unresolved verification withholds the answer. No post-Whole rescue occurs.

Unselected reports and Writer omissions can still lose evidence. Losing one condition can change an inference even when all numbers appear in the cited report. Both checks can mistakenly approve the same wrong claim, as the synthetic counterexample demonstrates. One explicit pooled analysis may have only one report. A cross-study inference still needs all sides. Two significance tests do not establish a driver or interaction.

## Measurement and CPU reproduction

`fast_summary` records wall_seconds, attempts, reserved, metered_prompt, metered_completion, peak_prompt, peak_context_reserved, usage_unknown, incomplete, challenge, query, empty, status and the alias and card maps. Each attempted stage records its cap, request hash and available usage. State.cost counts known usage only. Do not treat unknown usage as zero. The fast CLI records empty rows as errors and keeps question traces. Check the per-stage logs for invalid, truncated or missing evidence, even on a nonempty answer.

The CLI reports Harness initialization separately from threaded batch wall through per-question export and trace writes. Final aggregate file writes, model-server startup and shutdown, and any scheduler overhead are external. For distributed acceptance, time the actual coordinated batch including the required overhead and divide by all assigned questions. Do not average worker averages or treat throughput as single-question latency. Measure cold and warm runs separately. Keep queueing, per-question latency, peak context, challenges, losses, unresolved calls, fallback, errors and empty responses visible. One minute per question would require at least 49.1 aggregate generated tokens/s at the full normal cap or 59.8 at the full challenge cap before any other work. No throughput, actual token usage or quality target has been demonstrated by these CPU checks.

```sh
PY="$HOME/MedicalHarness/.venv/bin/python"
PYTHONPATH="$PWD/tests:$PWD" "$PY" -B -m unittest test_fast_core test_rank_pipeline test_corpus_export test_scope_fill_guard test_writer_delivery test_writer_completion
"$PY" -B -m scripts.fast_visibility
```

The 23 new synthetic tests exercise the real CLI, retrieval, admission, rejection, metering, export and parallel use of one Harness. The combined 57 tests passed. A separate CPU grammar conversion using XGrammar Grammar.from_json_schema succeeded for the seven synthetic wire schemas. No inference or server ran.

## Disclosed A, conditional evidence reachability

The six generation traces are pinned by docs/fast_dev_a.sha256. The offline report uses only the old plan, round-zero ranks and PubMed metadata, and the first three events through selection. All PMC passages are excluded because later retrieval can append them. The actual fast run will plan anew and include eligible PMC lines. The snapshot thus cannot predict real selection. The script emits coordinates and measurements only. Canonical output SHA256 is 4cfbf654abb2671bf3ad0ded6d0c39e1dbd6fd480dff7e79b989dfe2e8d25fea.

| Slot | Round zero | With abstract | Menu | Beyond old 30 | Old 30 absent | Extras with zero title overlap | Rows visible / available in separate blocks | Entire abstract guaranteed if selected |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 2090 | 2057 | 61 | 33 | 2 | 0 | 689/689 | 23 |
| A2 | 1543 | 1499 | 52 | 22 | 0 | 0 | 616/616 | 10 |
| A3 | 2063 | 2019 | 57 | 30 | 3 | 2 | 650/650 | 24 |
| A4 | 1706 | 1668 | 62 | 33 | 1 | 0 | 720/724 | 21 |
| A5 | 2597 | 2574 | 64 | 35 | 1 | 1 | 526/526 | 60 |
| A6 | 2340 | 2326 | 64 | 35 | 1 | 1 | 525/525 | 64 |

The screen menu occupies 15,947–15,993 UTF-8 bytes. It retains each old top-30 article with an abstract on this projection and adds 188 leads. The eight absent articles have no abstract. Title mismatch is a risk indicator only. Even a matching title may be a different study, subanalysis or time. No false-positive rate can be inferred. Each block tests at most seven adjacent menu entries once, with the real window packer. Blocks are separate counterfactual windows. A real request reads one selection. The last column applies a stricter sufficient bound for arbitrary co-selections of up to seven reports in this abstract-only menu. By the last turn of a report with n lines, each other report can consume no more than its n largest lines. Add the six largest such costs to the report's own cost and compare with 18,500 bytes. Failure to meet the bound leaves visibility unknown.

| Disclosed check | Round-zero rank | Historical initial 36 | Conditional abstract rows | Directly relevant source distinctions |
|---|---:|---|---|---|
| A1 11832527 | 22 | a6 | 11/11 | a3 groups, a5 time, a6 group incidence rates and a7 relative change have different roles |
| A1 11333990 | 985 | none | 11/11 | a7 four-year incidence and a8 trial risk reduction are distinct. A name from metadata cannot replace evidence |
| A2 36027570 | 41 | none | 11/11 | a2–a3 population and endpoint, a4 composite, a5 worsening, a10 report anchor |
| A2 31535829 | 53 | none | 11/11 | a2–a3 definitions, a4 composite, a5 first event, a10 report anchor. Preserve the first-event restriction |
| A5 17803904 | 23 | none | 5/5 | a1–a3 reported findings do not license a population taken from a different report |
| A5 23471409 | 9 | a3 | 6/6 | a3–a5 observations and qualified interpretation. The separate report must retain its scope |

A1's two papers occur together in block 6 and A2's in block 1. The A5 papers occur in different blocks, but both meet the stricter any-group bound on this projection. A1 and A2 do not meet that stronger bound. These checks show possible input visibility only. They do not establish a model choice, complete support, a score or improvement.
