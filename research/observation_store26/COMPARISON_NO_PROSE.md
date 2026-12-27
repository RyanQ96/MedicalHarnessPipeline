# Paired Writer control for lead prose

Does already-authored lead prose steer the Writer away from the excerpts or
the paired address contract? Pair each successful S47 W1 request with the
same request after deleting `text` from **every** card, including ordinary
cards without a role or a pair. Each transmitted card retains exactly `id`
and `source_ids`. The question, full sources (including excerpt text), ordered
paths, comparison units, system message, schema, ID choices and budgets stay
fixed. There is no replacement text or new instruction.

This offline adapter constructs bytes and decodes synthetic or caller-supplied
drafts. It makes no Reader or Writer calls. The tests establish the intervention
and its invariants. Whether a Writer changes its behavior remains unmeasured.

## Inputs and calls

Import `research.observation_store26.comparison_no_prose` directly. Supply
plain decoded objects with duplicate keys rejected at decode time.

* `payload` is the original `full_writer.project(state)[0]`, including leads.
* `roles` is the exact trusted partial map from U IDs to ordered `result` and
  `context` lists. Unproved cards stay in the payload.
* `units` is the approved S47 W1 data's `comparison_units` dictionary in
  P order. Supply only the survivors. No model reply or matrix decisions
  are inputs.
* `prior_writer_sha256` is the independently pinned lowercase
  `sha256(wc.wire("write", *prior_triple)).hexdigest()` of that successful
  control, including the leads, system, schema and envelope.

`prepare(payload, roles, units, prior_writer_sha256)` returns
`((system, data, schema), audit)` on success or `(None, audit)` on refusal.
Serialize the returned triple with `wc.wire("write", *triple)`.

`expand(payload, roles, units, prior_writer_sha256, draft)` takes the same
original inputs. It repeats validation and returns `(native_draft, audit)`
or raises `ValueError` for the entire request or draft. A stale or empty
control fails even for an ordinary draft. Use of P IDs is optional.
Each sentence can cite one U, two distinct U IDs in either order, or one P
alone. The external baseline wrapper handles duplicate U normalization before
this call. Raw duplicates, mixed P selections and unknown IDs fail here.
Only `comparison_units.expand` decodes the selections. It preserves sentence
text and expands a P to its two U IDs in witness order. Use the original
payload with `full_writer.expand`. No state, W2 or verification changes.

## Validation and audit

The adapter checks native U order and the complete S inventory. It builds
`comparison_matrix.review` locally and requires every supplied role to survive
unchanged. Each P must identify an oriented matrix pair in strictly increasing
numeric matrix order, with gaps allowed. P IDs must start at P1 and be contiguous.
The adapter gives only these witnesses, outcomes and modes to
`comparison_units.prepare`. This rechecks the original limits, exact question
locators, report overlap, physical pair collisions and duplicate outcome
targets for the same reports. The reconstructed data must equal the whole
payload plus the supplied units, including contexts and all nested fields.
The original W1 byte hash must match before deletion. Both wires must fit.

| Audit keys | Meaning |
| --- | --- |
| `status` | `ready`, `invalid_input` (including ineligible or lossy replay), `pin_mismatch`, or `writer_limit` (final wire refused) |
| `cards`, `sources`, `pairs`, `accepted` | Counts of cards, source aliases, eligible matrix pairs and pinned survivors |
| `prior_writer_sha256`, `prior_writer_bytes` | Reconstructed control digest and byte length |
| `writer_sha256`, `writer_bytes` | Treatment digest and byte length |
| `selected` | Successful expansion only. Ordered objects with one-based `position` and P ID `unit`, empty for U-only drafts |

On refusal, `prepare` returns only a fixed status in the audit. Audits omit user strings, excerpts,
outcomes, draft text, exception details and rejected decisions.

The caller must authenticate the original projection, partial roles, approved
survivors, successful run and byte pins. W1 cannot authenticate a role change
invisible on its wire, or establish what happened to any omitted candidates.
The structural checks cannot prove study independence or excerpt support.

## Offline synthetic checks

The workshop fixtures compare the complete wire with an all-positive S47
control and test fresh versus stale pins after changing leads. They cover all
6,195 one-through-four subsets of a 20-pair matrix with fixed synthetic labels,
all 350 singleton and ordered double selections across five fixtures (145 legal),
distinct P mappings, malformed inputs, aliases, overlap, collisions, detachment
and exact byte ceilings. The tests use native projection and expansion with a
synthetic record label. The launcher below isolates imports to the relevant
modules and supplies the label stub for the two companion synthetic suites.

```sh
CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' \
GIT_OPTIONAL_LOCKS=0 GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
for name in ("medharness", "research"):
    package = sys.modules[name] = types.ModuleType(name)
    package.__path__ = [os.path.join(os.getcwd(), name)]
export = sys.modules["medharness.export"] = types.ModuleType("medharness.export")
export.record_id = lambda d: f"PMID: {d['pmid']}, PMCID: {d['pmcid']}"
names = ["research.observation_store26.test_comparison_" + name
         for name in ("units", "matrix", "no_prose")]
unittest.main(module=None, argv=["unittest", *names])
PY
```
