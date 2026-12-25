# J1 — independent export audit (04, base 6b5c4c1)

**Scope:** a controlled change to the submitted evidence text, not a rewrite or a new
citation. `audit(state, base_row, treatment_row)` proves the structural delta relative
to a trusted final State. No real questions, answers, evaluation files, network,
model, service, index or other worktree are needed. It does not call the J generator,
use its candidate list or trust its ledger.

## What is established

| Question | Evidence in this checkout | Conclusion |
|---|---|---|
| Format and sentence links | `docs/rules.md:3–23`, `medharness/export.py:30–50`, `medharness/cli.py:101–102` | The local digest describes one UTF-8 JSONL object per information need, `metadata`, `response_str`, `sentences`, `references`. Each answer sentence has citation numbers; the excerpt belongs to the referenced entry. Keep the existing identifier field, never add both. |
| Granularity | `docs/rules.md:114–129`, `medharness/export.py:31–46` | **Local convention:** one reference per cited article in first appearance order. Deduplicate cited span IDs in encounter order across all answer sentences and join their texts with ` ... `. A change to one reference is visible to **every** answer sentence that cites it. The output does not assign an appended piece to an individual answer sentence. |
| Source boundaries | `medharness/corpus.py:39–59,73–92`, `medharness/pipeline.py:240–249` | `doc.abstract` is a normalized record field, possibly including section labels. The address is `key#aN` (zero-based split) with Unicode offsets `[start,end)`. Verbatim means exact in this field, not in raw XML. `corpus.sentences` is a heuristic, not proof of linguistic completeness. |
| Length and official acceptance | `docs/rules.md:123–129`, `docs/SPARK_v02.md:21,62`, `medharness/pilot.py:20–57` | **Unresolved:** official maximum length/units, permission for multiple pieces per reference and how they are assessed, `citation` vs `record_id`. The local audit checks IDs, placeholder excerpts and links, not an official length cap. No external FAQ or validator was consulted. Neither 420 nor ` ... ` is an attested contest rule. |

## Local contract

* Every already cited reference may independently keep its original text or append **one**
  literal ` ... ` (5 code points) plus one complete existing abstract sentence (≤415 code
  points). Limit = **net increase per article**, not final excerpt length, number of bytes,
  or whole-answer budget. Two changed entries can add 840 characters. A repeated citation
  of the same article does not create another allowance. `changed=0` is a valid no-op only.
* Reconstruct the original row with `export.render`, anchoring question and answer in
  State and taking the original team/submission IDs and identifier spelling from base.
  Validate cited article identities and all existing physical addresses against their
  own fields; reject duplicate article IDs, stale span contents and unbound citations.
* Independently split the **same** article's abstract. Require a unique sentence and
  unique literal occurrence, exact source slice and matching cached span if present.
  No requirement to be previously cached. Reject truncation, joiners, control characters,
  ambiguous embedded sentence boundaries and duplicates. NFKC/case/space folding only
  vetoes repeats within that reference; it can never admit a non-verbatim quotation.
  The punctuation rules are conservative and can reject valid prose. No parser can
  establish that an arbitrary accepted line is grammatically or scientifically complete.
* Rebuild only the permitted insertions and compare all other bytes. Reject field additions,
  deletions, reordered keys, changed markers, changed links, additional references, altered
  bibliography, excerpt prefixes or submission IDs. Do not apply a second round on top of a
  prior extension: the baseline must still match the original renderer.

## Use and limits

```python
from scripts.full_export_audit_04 import audit
receipt = audit(state, base_row, treatment_row)  # ValueError on rejection
```

State may be the original object or a dict with `qid`, `question`, `answer`, `docs`,
`spans`. Both rows must be native ordered dicts with the original string fields, or
both must be single-record UTF-8 `bytes` with optional matching LF. Dict mode checks
ordered compact UTF-8 **re-serialization**; it cannot detect a duplicate key already
lost by a parser. For exact file comparison, supply bytes: duplicate keys are rejected,
and only the new suffix inside each JSON string may be inserted. An encoder's standard
UTF-8 or ASCII-escaped spelling is accepted for the inserted text. No reformatting of
existing bytes is accepted. Input objects are never modified.

`base_sha256` and `row_sha256` hash compact, unsorted-key, `ensure_ascii=False` JSON
without LF in either mode. Per-reference `old_sha256`/`new_sha256` hash raw UTF-8
excerpt strings. `positions` are one-based answer sentence positions, not an attribution
of new support. Unchanged references have `sid`, `start`, `end` null. `semantic_verified`
and `official_limits_verified` are always false. This check cannot validate the external
provenance of State, a selection policy, semantic relevance, improved support, correctness,
score or eligibility. It cannot guarantee that adding context benefits all cited claims.

## Offline inventory checks

```sh
python3 -IB -c 'from pathlib import Path; import sys,unittest; sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/"tests")]; import test_full_export_audit_04 as t; unittest.main(module=t)'
```

15 fixture tests, including exact 420/421 limits, two independently extended articles,
repeated use of one article, forged span ordinals, source swaps, duplicate keys, stale
cached spans, complete vs fragment, code-point vs byte offsets, and a whitespace insertion
at all 881 boundaries of a fictional two-reference JSONL row. These are structural tests only.
