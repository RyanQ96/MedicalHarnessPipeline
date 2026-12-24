# Pair Bind offline check

The design is pinned at `33241a3`. The opt-in config `configs/fast_pair_bind.toml` extends the original Pair config and sets `fast.pair_bind`. Do not enable it outside Pair.

Recheck from this sparse working tree with the two inventory test files.

```sh
sha256sum -c docs/fast_pair_bind/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p 'test_fast*pair*.py'
```

The Writer still emits role, uses and text. The report grouping is a constraint on existing U identifiers only. For each U, the Reader has already checked the nonempty result and all context links against a single report. The constraint uses the same record_id as the parent gate. There is no new source, post-generation translation, trimming or sentence recovery.

* With ten U IDs interleaved across reports of sizes 5, 4 and 1, Draft 2020-12 validation accepted all 270 distinct ordered same-report paths of lengths 1–4 for results. It rejected all 5590 mixed paths for results while permitting those paths for relations. Prior result coverage, distinctness and report count for relations remain subject to the original Pair gate.
* A synthetic mixed result delivered despite the schema stopped at invalid_write, before Local. Direct injection bypassing the new schema still stopped at invalid_result_block. No reparsing, relabeling or partial delivery.
* The six and seven stage fixtures reproduced the parent bytes with the option absent. For identical valid replies, enabling the flag changed only Writer response_format (+440 and +523 bytes). Local, Whole, all remaining requests and rendered rows were byte-identical. The role, text, citations and output budget are unchanged. No production inference or constrained decoder was run.
* In a same-report case, falling stock and rising returns can still be misstated as both declining. A second case attributes the right trend to the wrong warehouse. An explicit veto at either verifier blocks each error. Two injected false approvals still deliver each. This constraint cannot prevent first picking a wrong report, missing one side of a comparison, or unsupported inference. A generator might also change roles or fail to form a valid first result. No improvement in coverage, speed or scientific quality has been measured.
