# Preserve scientific findings during comparison completion

## Frozen question and decision

Can a second writing pass keep supported results and clarify their conditions without sacrificing an existing supported answer? Keep the complete original as the delivery baseline. A preference for prose or an improvement over another revision alone cannot establish a gain over that baseline. Use the independent benchmark and blind evaluation protocol for outcome decisions. This implementation contains no grading, reference answer, target lookup or example-specific match.

| Arm | Upstream | Final Writer | Second pass | Verification |
| --- | --- | --- | --- | --- |
| O | Complete original with all late actions | Already delivered by the original CLI | None | Original path |
| B0 | Same terminal state | Shared first draft | None | Independent local and whole checks |
| B2 | Same terminal state | Same draft | Existing comparison completion | Independent local and whole checks |
| P | Same terminal state | Same draft | Preserve supported observations | Independent local and whole checks |

The opt-in product setting is `[full_writer]` with `enabled=true`, `order="uses_first"`, `revision="preserve_comparisons"`. Both menu expansion and rebinding remain disabled. Only the second system message differs between B2 and P. The question, positions, source mapping and order, response schema, transport, sampling and caps stay fixed. Revision cannot move a source or change a position count. The prompt asks for a check of direction, estimate, uncertainty, time, population and each arm's own evidence. It can remove unsupported qualifiers or leave a complete statement alone. These are instructions. Neither schema validity nor a positive support verdict can establish that an omitted result was preserved.

## Two independent stages

Run from this worktree with the original virtual environment interpreter and the SGLang compiler tools on PATH. The live modes use a separate authorized device handoff. All checks and replays run without model requests.

```bash
export PATH=/home/qiurui96/.conda/envs/sglang/bin:$PATH
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH="$PWD"
PY=/home/qiurui96/MedicalHarness/.venv/bin/python
"$PY" -B -m scripts.preserve_upstream check --questions "$QUESTIONS" --sha "$SHA" --out "$SOURCE" --code "$UP_CODE" --plan "$UP_PLAN"
"$PY" -B -m scripts.preserve_runner check --source "$SOURCE" --original "$ORIGINAL" --up-plan "$UP_PLAN" --out "$OUT" --mode dev --code "$WRITER_CODE" --plan "$WRITER_PLAN"
```

Choose a fresh directory under `data/` for each stage and each shard. For a new batch, use `prepare` without `--plan`, then `check` against the resulting plan digest. The code digests are SHA-256 of `upstream.sha256` and `writer.sha256`. Use `dispatch` once for a locked live batch, then `replay` with the same arguments. Upstream replay reconstructs the CLI export from saved state and verifies the attempt ledger. Set `ORIGINAL` to the SHA-256 of `$SOURCE/original.lock`. The Writer accepts `--mode release` for O and P only. For a preselected sub-batch pass one-based increasing `--ordinals` such as `2,5` to prepare, check and dispatch. All ordinals remain relative to that original shard.

* The upstream controller verifies the original main revision, effective single-draft configuration, indexes, weights and compiler environment. It reads question-only JSONL and invokes the original CLI in the read-only source tree. The CLI and both model services share a supervised lifetime with six workers and offline model access on GPU2. MedCPT uses the original device configuration. One batch permits at most 200 attempts per question and a four-hour supervised lifetime including shutdown reserve. Shard large panels before running them.
* Upstream records live in `original/run/`, including ordered answers, traces, plans, errors and the manifest. Physical starts, POST bytes and sanitized public receipts live under `original/attempts/`. A failed upstream row stays in every arm. Public receipts with invalid or unfinished generation can have null content. Private reasoning is never requested for review.
* The downstream controller reconstructs the exact stored State and checks the original CLI answer bytes before projecting cards. It does not run another upstream. It uses one Qwen lifetime followed by one GPT lifetime per shard. The only shared physical request is the first draft. Both revision requests are reconstructed from that first reply and checked for the sole allowed system-message difference. Their order alternates. Three independent admission orders follow all six permutations. Admission never reuses a vote, even when the payloads coincide.
* Development uses at most nine physical attempt slots and 24,576 reserved completion tokens per question. Release uses four and 10,240. A failure consumes its slot. A local context-size skip is recorded separately from an HTTP attempt. Never sum the three logical Writer costs as physical spend. Add the upstream cost once per shard. Availability of a shared first draft does not guarantee either revision is reached.

## Audit, replay and stop conditions

Each arm writes `<arm>/answers.jsonl` with the original CLI encoding and question order. `items/<ordinal>/output.json` contains the question ID, state and export hashes, original bindings, candidates, terminal outcome, ordered evidence links, logical cost, events and physical cost. B0's candidate is the first draft. The revised arms retain `first_draft` before their second pass. Inspect the original public receipt for invalid outputs that could not produce a candidate. Every call is under the item's `calls/` with request bytes, start record and sanitized receipt. Archive the per-item generation and item locks, the batch plan, results and completion locks, the services' start and stop records, and any failed launch.

Use `replay --only N` for one sealed item without sending any requests. A failed batch may replay a previously sealed item for diagnosis only. A partial batch cannot produce a complete assessment. An authorized new physical run needs its own preselected ordinals, new output directory and its own lock. No automatic resume, substitution, candidate selection or overwrite occurs. An interrupted or corrupt input is an execution failure. A well-recorded model failure follows the original fallback. Keep both outcomes visible in the denominator.

The synthetic suite exercises the production Writer, admission and export using scripted replies. It also deliberately demonstrates supported but incomplete wording. The tests do not establish model quality or a competition result.
