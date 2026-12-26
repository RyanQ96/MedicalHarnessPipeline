# S30 · Missing conditions before the first Writer request

An opt-in assay between atomic verification and W1. A checked finding may cite a
result while omitting the methods line that distinguishes its scope. This module
offers one question-conditioned decision per original U and missing passage.
It never calls a backend or changes the adapter, policy, defaults or upstream proof.

## API

Use the original pre-W1 state and the **entire** native triple. Retain the
original snapshot, sent bytes, decoded reply and separate audit. This example
replays only the fictional tile fixture.

```python
from research.observation_store26.test_condition_links import fixture
from research.observation_store26 import condition_links as links
from medharness import full_writer

original = fixture()
native = full_writer.project(original)
review = links.offer(original, native)  # adapter.Review or None
assert review is not None
sent = review.wire                     # existing local contract, no dispatch
key, = review.schema["required"]
reply = {key: {"C01": "different_scope", "C02": "required_population"}}
audit = links.validate(original, native, sent, reply)
assert audit["status"] == "proposed" and audit["reason"] == "unverified"
candidate = links.apply(original, native, sent, reply)
augmented = full_writer.project(candidate)
assert augmented[1] == audit["augmented_aliases"]
```

An absent offer means keep the baseline. For diagnostics, validation also
accepts `None, None` as sent and reply and never proposes on that input.
The caller supplies a decoded JSON object from a duplicate-key-rejecting parser
such as `json.loads(text, object_pairs_hook=full_writer._unique)`. An ordinary
dict cannot recover keys already discarded during parsing. Raw strings,
generated prose, extra keys, missing votes, arrays and out-of-role votes fail
the closed schema. No source IDs are returned by the reviewer.

Both validation and application reconstruct the review and require byte-identical
sent bytes. The system message gives the exact response shape and vote meanings.
The single object key binds the compact C names to a digest of the native triple,
ordered answer and evidence, original proofs, replayed maps and addresses. It
changes even when two passages at different addresses have identical text.
`another_result` says the passage itself contains a result and conflicts with
any positive vote for it. `different_scope` is local to one observation. A
passage can apply to several cards only through separate required votes.
`incidental` and `uncertain` never add anything. One invalid or conflicting
response invalidates the whole proposal.

## Eligibility and rollback

- The adapter's pre-W1 gate calls `research.writer_lineage26.project` against
  the saved native projection. Its direct proof already replays the original
  report window, graph, ordered check, result and context witnesses, and study
  pick when applicable. A report check can precede mapping. Both must precede
  W1. Repaired, ambiguous or unproven cards stay visible without a vote.
- Resolve the proof's exact map event and report. Group explicit population,
  intervention, comparator and conditions edges by original span ID in reader
  order per U. Ignore any span in **any** native U, any mapped result including
  unselected findings, titles, identity edges and registration pointers. The
  last two exclusions apply even to dual-use lines. The replayed reader window
  contains only title and abstract, so only nonempty abstract passages qualify.
  No neighboring lines, text matching, number filters or cross-report lookup
  select candidates. Report equality never proves study identity.
- The reviewer sees all current native cards and cited passages, with result
  and context labels where proven. A positive enum must match a mapped role.
  The passage must be necessary for an explicit question clause or to distinguish
  scope and must apply to this specific observation. The question supplies no
  facts. Semantic mistakes remain possible even with structurally valid votes.
- The assay inherits the adapter's 1–10 card bound. Each graph has at most four
  eligible edges, hence at most 40 votes. The original and revised Writer wires
  and the local review each require serialized bytes plus the contract completion
  cap and 1,024 reserve to fit 32,768. Oversize inputs abstain in full. The
  original-path replay also re-splits cited sources, including excluded rows.
  Malformed or dangling evidence and duplicate evidence IDs fail closed.
- `validate` returns `status`, `reason`, `links` and available diagnostics.
  `paths[uid]` records the one-based answer position, original span and alias
  lists, original proof or refusal, and, on proposal, augmented span and alias
  lists. Proof aliases always refer to `original_aliases`. Use stable span IDs
  to follow them into `augmented_aliases`. `candidates` retains all mapped roles
  and result IDs. Only `links` lists the proposed additions. No-op returns
  `status="no_op"`, empty links and the input state itself from `apply`.
- `apply` replays the inputs independently of the audit. On success it returns
  a deep copy with detached answer rows and evidence. It appends selected IDs in
  menu order, adding each ID to evidence at most once. Historical events, marks,
  text, earlier paths and excluded rows survive, including when they shared Python
  objects. A proposed longer row matching another historical check is refused
  to avoid inheriting its verdict. Native reprojection must match the entire
  independently expected triple, including hash-sorted aliases, sources, every
  U and excluded positions. Any mismatch rolls back the entire proposal.

**The original proof covers only the original path.** Keep the two snapshots
separate. The augmented state is a proposed Writer input. It confers no new
verification or trial identity. Deployment would require downstream verification
and a rollback decision by 00. Reachability, semantic accuracy and end-to-end
effects have not been measured.

## Reproduction

Base commit `448ed6be74d1b0eac7302d89148d5859be4c4cab`. CPU-only tests
use fictional inanimate objects and hand-authored replies. Under `-S`, the
existing test helper supplies an import-only placeholder for the unused index.

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest research.observation_store26.test_condition_links \
  research.observation_store26.test_store research.writer_lineage26.test_lineage
```

48 tests passed, including 15 S30 tests. In the example, C01 abstains on the
dusk observation. C02 adds `tile#a2` only to U2 at original position 3. Its
aliases change from `[S2, S5, S1]` to `[S3, S6, S2, S1]`. U1's S4 becomes
S5 and U3's S3 becomes S4 without changing their cited spans.

| Synthetic request | SHA-256 of wire bytes |
| --- | --- |
| Original W1 | `ee5818e70cac2510869819c1aa40fa1ed5c393a32b173927d8a04839c09e2531` |
| Local review | `0606efdc38979c56d47b910b48067757d8d7d755949a703ed46523e4928ed2e1` |
| Proposed W1 | `a38832e49945167c80e038affe25e1d265f3d5d9de716118ce2ff253a38a3f43` |
