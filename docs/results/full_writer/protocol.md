# Preserving scientific conditions | Shared upstream for the original and full Writer

## Fixed comparison boundary

Start once from the exact six retired questions in P7 order. No prior plan, evidence window, candidate, synthesis, vote, target or cache is provided. Use the original main package at ced3a33dd861ec924f530067981a51ee8e7f9906. Its actual command is medharness run with explicit config, question file and new output directory. The project does not designate a unique production configuration. This paired development comparison specifies w15_recheck.toml as the original. Its resolved settings hash is 5de175be42e770007b9799cee10be552e49ca172f4893763a6d41a53d7979d79.

Run the command inside that checkout with bytecode and git index updates disabled, using read-only original assets and absolute output paths under the separate competition worktree. Only the loopback URLs change in the effective settings. Keep six workers, local Qwen3.5-35B-A3B with thinking off, GPT-OSS-20B low, CUDA MedCPT, original prompts and completion caps. Preserve the original single draft, zero ordinary policy rounds, expansion, verification, report and study reading, scope G including comparisons and fallbacks, then reconsideration with confirmation. The exact final state returned by Harness.run feeds both the CLI exporter and trace. No additional endpoint receives the inputs.

Retain all six original answers including failures, all terminal trace fields including docs, spans, evidence, answer and events, plan files, errors, configuration, audit and physical cost. Check each successful final state by reconstructing it and calling the real exporter. Keep an exact manifest of all run files before sharing the frozen state with the separate Writer delivery tree. Require identical original inputs for both B versions. Never regenerate the upstream to improve the score. A missing terminal trace is a failed item. Further Writer calls are outside this budget and require a separate handoff.

## Baseline integrity

The original and d8a4e38 versions have three changed shared source modules. Pipeline defaults to arm A and retains the draft, ordinary verification and acquisition path. The optional retention override in expansion and a B-only citation source in focus are off. The empty-focus fallback keeps the previous draft. Added modules are inactive. The test loads both packages from their original git objects and compares synthetic state and event transitions on four paths, including no new evidence, empty focus, confirmed addition and veto. Stubs replace retrieval and model outcomes. This verifies the active branches to the extent exercised. It makes no assertion of model determinism. Run the actual baseline against main, with no development overlay on the package.

Source, question-only input, inherited runtime config and asset identities are locked in assets.json. Index identities cover managed files, metadata, sizes and modification times. Check the dense vectors, PMIDs and MedCPT files by digest. Pin the language models by snapshot revision, weight index, cached blob addresses, file sizes, modification times and small-file hashes. The multi-gigabyte shards and lexical postings are not rehashed in full. Offline tokenizer/model loading only. The CPU dry run verified 39,166,107 PubMed documents, 22,517,875 PMC passages, 511,674 dense vectors, repeatable dense results on invented text and one batch of 32 long synthetic cross-encoder pairs. CPU inference would change the query encoder from bfloat16 to float32. No substitution in this run.

## Resource boundary

Run a single supervised lifetime on an independently rechecked idle GPU 2. Use its UUID in all three owned process groups. Require no other compute process or port owner. Bind only localhost 32571 and 32572 with separate initialization ports 32671 and 32672. Load Qwen first, then GPT, then the CLI. There is no inference probe. Bound each server to 98,304 total cache tokens, 32,768 context, 4,096 prefill chunks and at most eight running requests. Cap the Qwen recurrent cache at 64 entries. The original 32,768-token context and per-request generation options remain fixed.

| Point | Required free device memory |
|---|---:|
| Before Qwen, idle | 170 GiB |
| After Qwen and again before GPT | 76 GiB |
| After GPT and again before starting the CLI | 30 GiB |
| During the run | 12 GiB |

SGLang measures available memory before each load and reserves slack from that measurement. The static fractions are 0.52 for Qwen and 0.64 for GPT on the remaining pool. On an initially free 178 GiB these correspond to illustrative static budgets of about 93 GiB and 55 GiB before explicit cache limits. CUDA contexts, quantization conversion, workspace and graphs can alter actual usage. Enforce observed free memory, process ownership and the live heartbeat. Limit the CLI allocator to 7 percent of device capacity. The dense matrix accounts for about 1.46 GiB at float32. The remaining allocation covers query encoding, reranking and buffers. Stop on an unauthorized compute process, ownership loss, OOM, budget violation or failed safety check. Terminate only process groups started by this supervisor. Record startup and final free memory, cost and failure status. Never switch devices or automatically retry a failed setup.

## Meter and stopping rules

At most 200 physical requests per question and 1,200 overall, with a four-hour wall limit including startup and shutdown. Reserve the final 240 seconds for shutdown. Count attempted dispatches before HTTP, including a dangling start. Disable the client's transport retries and redirects. Keep the exact request digest, model, current question, fee-relevant usage, finish, elapsed time and error class separately for every call. Distinguish unknown usage from zero. Normal pipeline-level repair decisions remain enabled and count against the same cap. No raw model transport response or private reasoning is saved by the meter.

The CPU-only verifier is the default operation of scripts.full_writer_run. Live dispatch remains subject to independent review and a new explicit GPU handoff. A retained failure cannot be replaced with a different question or another draw.
