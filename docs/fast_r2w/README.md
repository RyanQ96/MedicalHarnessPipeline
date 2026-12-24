# R2-W | CPU handoff

Run `bash docs/fast_r2w/check.sh` in this worktree. The script loads two original Fast modules from local Git and uses only fresh fictional inventory fixtures. It injects stock records at the retrieval boundary and deterministic responses at fast_backend. Harness.run, initial and supplemental Reader windows, schema checks, sentence routing, Whole resolution and render run locally.

Use configs/fast_r2w.toml to select fast.writer_synthesis=true. The only runtime difference allowed for identical inputs is the system message of write. Enabling this field without R2 pointers or with a nonboolean value stops before planning. Existing V3 and R2 users need no changes. Both absent and false controls reproduce all 13 requests and two renders for each version across the ordinary and supplemental fixtures.

R2-W requests a supported directional answer and same-outcome comparisons with all premises linked in the sentence. Separate report-level estimates retain their arm mapping, period and uncertainty. An explicit pooled result can still use one report. The wire comparison checks every byte outside the system string including the original source table, observation order, user payload and decoder schema. The Writer cap stays 832. Six calls reserve up to 2944 completion tokens and seven reserve up to 3584. No atom fallback or rewrite.

## Boundaries

* The fixed replies isolate the wire change. New drafts can change both verifier requests and exports. Never reuse a vote after divergence.
* A number present only in the question is statically rejected, which can remove the whole affected sentence. Publication years and title digits can satisfy the existing numeric presence test even when the date is unrelated to observation time.
* Missing sides, swapped arms, different periods or quantities, equivalence from a null finding and causal overreach still depend on semantic review. Forced rejections test routing. Forced double approvals show that wrong claims can survive. An unsafe residual stops the answer.
* This tests compatibility and failure paths only. No inference or evaluation was run. No measured improvement, speedup or permission to execute follows. Keep the candidate off if any real comparison loses supported conditions or conflicts, adds unsupported assertions or introduces empty answers.
