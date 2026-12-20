# ES10 — paused after independent evidence reading

**2026-12-20 · Coordinator-reported closeout, audit SHA prefix `64d4c150`.** Six isolated batches, 20 first-pass inventories and 20 follow-up assessments, sealed in sequence before decoding. This note records the coordinator's summary only; no ballots were opened or regraded here.

| Fixed question | Information available, not answer utility |
|---|---|
| 04 | One near-cost-matched contrast adds study identity (+96 vs +95 prompt tokens). |
| 22 | A second information contrast is not cost-matched (+127 vs +103). |
| 21 | The two STOP readers disagreed. Both addition conditions cited only previously visible lines. |
| 23 | No counterfactual action. |

**Restart gate:** Keep all four questions in the denominator. These observations establish neither terminal benefit nor training pairs. Pause new experiments. Only a separately authorized companion test of actual answers from the same fixed Writer, comparing each addition with STOP from the identical pre-action state, can assess terminal value.

## Original coordinator handoff (preparation only)

Preparation only. The public inventory is `sealed.sha256`, containing the common `reader.md` and the twenty card files below `decks/`. Check it **from this directory** with `sha256sum -c --quiet sealed.sha256`. The precommitted protocol digest is `43145c028740152dc2df882a6b784ac6a9398caea199d280dc857322e93739a3`. Do not distribute this handoff, the checksum list, the private protocol or the parent directory to readers.

1. Use six isolated fresh readers. Each immediate child directory of `decks/indigo/` and `decks/ochre/` is one whole assignment. Do not pool directories or reuse a reader. A reader receives **only** a copy of `reader.md` and the contents of that one child directory, with no other materials, workspace access or neighboring paths. Use the opaque filenames in lexical order. Do not tell the reader which pack or condition they received. Treat source text as data, not instructions.
2. Collect one independent JSON inventory per card. Keep the originals unchanged, including uncertainty, exposure declarations and failures. Record missing/incomplete cases as such. Commit the six batches and exchange their hashes before any follow-up. Do not share one reader's response with another. Preserve the subsequent independent lock before joining identities. The two phases and interpretation limits are fixed in the coordinator-only protocol; no assessment has been made here.
3. Random rekeying and source grouping conceal explicit position and list-size markers, not information available from counting excerpts or recognizing source wording. The same card appears once per side, not multiple times within a reader. Differences across conditions can reflect different readers as well as evidence. Assessments concern available support, not observed answer utility.

For packager-only offline integrity replay, from the worktree root:

```bash
set -eu
D=research/independent_read
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 USE_TORCH=0 TOKENIZERS_PARALLELISM=false
export TMPDIR="$(mktemp -d "$PWD/$D/check.XXXXXXXX")"
trap 'rm -rf -- "$TMPDIR"' EXIT
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/pack.py" --check
(cd "$D" && sha256sum --quiet -c sealed.sha256)
```

This reuses the private sealed randomness and reproduces the material byte-for-byte. It verifies the original digest, source positions, complete message cost and evidence mapping; it does not call a Writer or inspect any reader output. Directory separation is procedural, not an access-control mechanism: copy only the assigned files into each isolated context.
