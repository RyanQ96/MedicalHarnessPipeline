# I — one optional replacement on a completed, admitted answer

The implementation follows the bounds in PLAN.md. The unchanged Harness never imports it.
The only entry is in `medharness.full_merge`. There is no transport, live runner, service
configuration, CLI switch or authorization in this component.

## Contract for a caller

```python
from medharness import full_merge

option = full_merge.eligibility(terminal)
# A caller must authorize and supply the bounded backend separately.
result = full_merge.step(terminal, backend)
audit = result.events[-1]
if audit['status'] == 'failed':
    raise RuntimeError(audit['reason'])  # retain the ledger and stop
```

The input is a trusted 6d9774e ordinary terminal State before any later augmentation.
The caller must authenticate its provenance. The module does not load files or verify
run signatures. The ddb720e ceiling was moved byte-for-byte to `_merge_bound.py`.
`eligibility` returns only status and 1-based [anchor, tail] pairs. Only structural_only
reaches a backend. Reusing the same original State in separate calls would start over.
The caller owns persistent request uniqueness and must prevent re-entry.

`step` requires a callable even for ineligible inputs and returns a new State. It appends
one event per backend attempt and one terminal full_merge event. Only accepted changes
answer. All other statuses preserve the original answer, evidence and original export.
No previous event, including the ordinary Writer's admitted rows, is replaced.

| status | meaning |
| --- | --- |
| skipped | No structural opportunity. Zero attempts. |
| abstained | Explicit keep with empty text. |
| rejected | Substantive veto, unresolved address, static issue, any deletion or nonempty defect. |
| failed | Invalid receipt, usage, missing or invalid ballot, exception or invariant failure. Stop. |
| accepted | All checks passed on the actual replacement. |

The mandatory callback is `backend(tag, raw_bytes)` returning
`dict(finish='stop', value=public_json_object, prompt=int, completion=int)`.
Use the unmodified bytes. Enforce identity, context with reserve, budgets, duplicate-key
rejection and single-send accounting **before or during transport**. The component checks
usage and context again on return. It has no tokenizer or transport. Only public JSON
values belong in this interface. Do not retry after any exception or unknown outcome.

| ordered tag | native wire role | model | reserve |
| --- | --- | --- | ---: |
| merge_propose | write | Qwen off | 2048 |
| merge_loss | local | GPT low | 3072 |
| merge_local | local | GPT low | 3072 |
| merge_whole | whole | GPT low | 3072 |

An attempt uses a prefix of that table, up to 4 calls and 11264 additional output tokens.
For every call the prompt plus full reserve must fit 32768. There is no clipping.
An attempted callback may stop before sending. Only external receipts prove physical sends.
Each per-call event includes tag, role, model, cap, request_sha256, status, valid and usage
when available. Valid public values have a value_sha256 of canonical `p.line(value)`, distinct
from a raw receipt hash. Valid means protocol-valid, never semantic approval.
The final event stores calls, attempts, reserved, elapsed, status, reason, fallback, pairs,
and available public propose/loss/local/whole values plus proposed rows and gate diagnostics.
Count usage once from per-call events. A failure without usage is still an attempt.

## Exact intervention

Draft and completed rows keep their own source IDs. Only excerpts already cited in the
ordinary answer are projected. No old votes, model reasons or excluded evidence enter the
requests. The proposer can keep or supply a single sentence, never choose links. The summary
takes the entire anchor paths in trailing-report order. The comparison reviewer additionally
sees the exact proposed combination. Its keys Dn refer to original tail positions. A positive
side needs its own non-title result address, two preservation decisions, direct support
and unambiguous attribution. For carried identity, the review must locate the identifying
phrase in the final sentence once, in pair order without overlap, and name that report's
source. The phrase locates the attribution. It is not proof by string matching.

The entire candidate must pass the original static screen. Local uses the original cases
in reverse order. A missing vote fails, a negative vote stops before Whole. Whole must see
the entire new combination in order and clear every sentence. Even safe partial deletion
rolls back. As an additional conservative veto, any nonblank defect blocks adoption,
including an unhelpful placeholder. Native request bytes and schemas for these two gates
are unchanged for identical inputs. The final check uses the real renderer for prefix,
citation numbering, record IDs, excerpts, bibliography and the summary's article order.

## Offline verification

From the isolated checkout run the following command with the project's existing interpreter.

```sh
/home/qiurui96/MedicalHarness/.venv/bin/python -IB - <<'PY'
import os, sys, unittest
sys.path.insert(0, os.getcwd())
def offline(event, args):
    if event.startswith('socket.') or event == 'subprocess.Popen':
        raise AssertionError(event)
sys.addaudithook(offline)
suite = unittest.TestSuite(unittest.defaultTestLoader.discover('tests', pattern='test_full_'+name+'.py')
                           for name in ('comparison', 'merge'))
result = unittest.TextTestRunner().run(suite)
sys.exit(not result.wasSuccessful())
PY
```

The inventory-only harness uses `warehouse()[0]` from test_full_comparison and
`Backend()` from test_full_merge. They are scripted tests of wiring and veto behavior.
There is no evidence here about model accuracy, runtime fit or real eligibility. Ordering
and source checks can reject swapped phrase positions. If report names are swapped while
phrases stay in order and the semantic reviews all miss it, the wrong answer can still pass.
The same limitation applies to a hidden subgroup, omitted exception or unsound inference.
