# 04 — fixed historical Writer boundary (offline only)

**Historical pairing is possible at the logical first-draft boundary. Complete response replay of the entire chain is not.** This does not reproduce a current full-chain run, confer execution authority, measure speed or establish any quality improvement.

## Evidence and limits

The source set is six SHA-pinned public files selected by the previous four-slot intake (intake SHA `131cbbfd6eb6a4d9f78e7886bd3beeae6c8bb9955b69c6a789a018be0833f5b5`). No intake rescan. A1 replaces the original tail at `scope_pick`, A3 at `full_writer_write`. Replaced events are not appended or counted again. A3's shared first write is also checked against the original request, token counts, binding and draft; its replacement records zero seconds. A1 must use the new scope and Writer, not the original trace's final answer.

* Derive pre-Writer evidence in order from the last selection including retained IDs, claim decisions and recorded merges. Check selected options, reconstruct scope candidates, facets and eligibility; use the original `scope.finish` and `reconsider.run` with recorded public structured values and inert clients. Compare the entire resulting event sequence after `scope_pool` ignoring only event clocks, and match `original`/`prior_evidence`. A2's accepted addition is vetoed on confirmation. Restore the actual prefix logs, not replay timings. No live selection, index query, generation or HTTP.
* This checks **continuity of the recorded scientific state** and decision transitions, not every upstream request or reply. Only 2 of 446 upstream usage rows have a request digest; those are not relied on as verified HTTP. No independent initial snapshot or transport archive is assumed. `docs`, `spans`, `plan`, `rounds`, `done`, question and IDs are the pinned trace fields: the selected late path reads these, it does not rebuild initial retrieval. The complete pre-Writer state is a trace-derived logical snapshot, not an authenticated memory image.
* `full_writer.project` determines card order, physical IDs, aliases and exclusions. The first draft's schema permits only `sentences` and two required fields per item. The trace stores `field_order`, `uses`, `first_draft`; `expand` must reproduce the bound text and ordered addresses exactly. `valid=True` in `ask` requires `finish=='stop'` and schema validation. The offline shim uses that **logical implication** and the original public usage; no missing content, clock, ticket or raw reply is invented. The draft is the parsed value, not original model-output bytes.
* Both original 6b5c4c1 and disabled 6d9774e `deliver` capture the same historical Write, Complete and Local bytes. Ordinary Complete's position-keyed **values** follow uniquely from candidate text and the fixed schema, not the original key order or serialization. A3 logs the actual binding decision. Stop before returning a Local result; reconstruct Whole from the recorded retained indices, **not** fake votes. Across the four slots all 16 request hashes match. `kept`, `final_indices`, `admitted` and the trace answer match, but Local/Whole raw and full structured replies (e.g. defect strings) cannot be recovered. A1/A3 embedded exports re-render identically with their recorded metadata. A2/A4 final answer and evidence are checked; no independent export file was used.
* Only A3 has a historical `relation_completion` field. Explicitly enabling it in the control for all four is byte-compatible here: `offer` is empty for A1/A2/A4 and nonempty for A3. That does **not** prove the historical switch was enabled everywhere. For changed slots the treatment stops at Complete without feeding old Complete or admission values. The entire wire except system content matches. For A3 binding the switch has no effect: verify as a fixed historical observation, not an independent new sample, and do not emit a runnable cut.

| slot | upstream events | W2 path | W2 delta bytes | retained logical usage | obsolete |
|---|---:|---|---:|---:|---:|
| A1 | 160 | ordinary | +698 | 113 | 3 |
| A2 | 129 | ordinary | +698 | 88 | 3 |
| A3 | 165 | binding | 0 | 121 | 0 |
| A4 | 186 | ordinary | +698 | 131 | 3 |

The historical pairing ceiling is 453 usage rows (489275 input / 69601 output), **not** 453 reconstructible receipts. Discard 9 old rows (22060 / 1977). A hypothetical authorized suffix has at most 3 × (Complete 2048 + Local 3072 + Whole 3072) = 24576 completion tokens and 9 calls, potentially fewer on failure/filtering. New Local/Whole bytes and model outcomes are unknown; a later byte collision does not reinstate old votes. This audit has no other-run or unknown-request ledger. A separate authority must resolve that boundary. Tokens for the changed prompts, server/template versions, model state, concurrent scheduling, randomness, index drift and actual elapsed times are not established here.

## Reproduction and interface

Base `6b5c4c1033c2378a0538d5bef91f7c047e24b73f` → `6d9774ebdaf24347eefc82c35b791f2218102350`. Only `comparison_completion.py` and `full_writer.py` differ among package modules. The audit reads SHA-pinned local copies of these two base blobs. To reproduce in a separate checkout with the same sibling data layout (no lazy fetch):

```sh
export CUDA_VISIBLE_DEVICES='' GIT_NO_LAZY_FETCH=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
PY=~/MedicalHarness/.venv/bin/python
mkdir -p data/local/timing/control-6b5c4c1
for m in full_writer comparison_completion; do
  git show 6b5c4c1033c2378a0538d5bef91f7c047e24b73f:medharness/$m.py > data/local/timing/control-6b5c4c1/$m.py
done
"$PY" -IB scripts/full_cut_04.py | sha256sum
"$PY" -IB -c 'from pathlib import Path;import sys,unittest;sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/"tests")];import test_full_cut_04 as t;unittest.main(module=t)'
```

Report SHA256 `913584828274e89f5e99a77da171ac08b3dea9bc1f9eeb155123de8f416c0a24` over `compact(report)+b'\n'`. After imports, `sys.addaudithook(m.guard)` restricts reads to the pinned paths and blocks socket/subprocess activity. Use one isolated process, not a shared server: replay temporarily replaces module attributes. `report,cuts=m.audit()`; only the report is printable. `m.verify_cut(cut)` checks its components and fixed receipt seal. Pin the module and report independently before comparison. No slot assignment or choice uses the output seals. `Boundary` contains sensitive public generation data in memory; never print or persist it. No model backend, post-cut execution, new votes or service authority are provided.
