# S58 result ledger

S58 prepares one explicit W2 input after W1. It asks for concise prose organized
around the measured results relevant to the question. A passage that defines a
condition can qualify a result without making every descriptor a separate claim.
The builder performs no inference and leaves native W2 output schema, apply,
validation and export unchanged.

```python
from research.observation_store26.result_ledger import prepare

triple, sources, rows, audit = prepare(
    payload, uses, first, prior_complete_sha256, options, evidence,
    roles, edge_roles, bound_complete_sha256,
)
```

## Binding and trust

The first six arguments go directly to [S57](MAP_REBIND.md). The prior pin
covers the original explicit W2 request. The bound pin covers the native
explicit W2 request **after** S57, before adding the ledger. Use the lowercase
hex digest of `sha256(wc.wire("write", *native))`. For S57 `ready`, the native
request is its returned triple. For `unchanged`, S58 regenerates it with
`cc.request(payload["question"], sources, rows, explicit=True)` and the two
pins coincide. S58 checks the bound pin before projecting any roles.

00 authenticates the original signed public artifacts, inputs, unique card
paths, role and edge assignments, options, anchors and pins. Different card
paths or anchors can yield identical native W2 bytes. The pins cannot certify
those choices or unused metadata. 00 also owns control replay, data, integration
and evaluation.

## Three added fields per position

All pointers are 1-based indexes into that position's unchanged `excerpts`.
The added fields contain no card IDs or prose.

- `result_paths` has one entry per card in W1 `uses` order, including equal
  paths. Supply `roles` as a dict keyed by the subset of original U aliases
  with a unique authenticated path. Each value has exactly two lists, a
  nonempty `result` and a possibly empty `context`. Their concatenation must
  equal the original ordered, duplicate-free `source_ids`. The entry maps
  both lists to indexes and leaves `unresolved` empty. For an omitted card,
  only `unresolved` is populated, with its whole original path. A shared
  excerpt keeps its role separately on each path.
- `method_edges` has one label list per excerpt in order. Supply `edge_roles`
  as a dict covering exactly the returned S aliases, including unused and
  S57-added sources. Lists may be empty. Each preserves the supplied order
  of distinct labels drawn from `identity`, `population`, `intervention`,
  `comparator` and `conditions`.
- `extra_context` contains one pair per applied S57 option at this position
  in option order. `result` points to the option's original anchor and
  `context` to the appended excerpt. This is a proposed reading link.
  The writer must check its applicability in the excerpts.

## Outcomes

Success returns a detached `(system, body, schema)`, S57 sources and rows,
and exactly `dict(status="ready", rebind=rebind, bound_complete_sha256=bound_complete_sha256,
proposed_complete_sha256=sha256(wc.wire("write", *triple)).hexdigest())`,
where `rebind` is the full S57 audit. Invalid input or pin drift returns
`(None, None, None, {"status": "invalid_input"})`. A failed S57 or S58 write
budget check returns the same shape with `"over_budget"`. The added bytes can
exceed the budget even when native W2 fits. Nothing is truncated.

## Offline checks from the checkout root

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_OPTIONAL_LOCKS=0 GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -IBS -c 'import os, sys, types, unittest; sys.path.insert(0, os.getcwd()); sys.modules["tantivy"] = types.ModuleType("tantivy"); unittest.main(module=None)' -v research.observation_store26.test_result_ledger research.observation_store26.test_map_rebind
```

The fictional cart tests check structure, alignment, detachment and byte limits.
They cannot establish how well a writer follows the instructions.
