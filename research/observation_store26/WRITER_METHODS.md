# S31 · Sentence-level method choices in W1

This adapter moves the decision about a missing condition into drafting. It
makes no calls and changes no upstream finding. A Writer can read a method
without citing it, use it on one sentence and omit it on another sentence
about the same U. Selection proposes an unverified citation. Study identity
and applicability remain unknown.

## Contract for 00

Import `research.observation_store26.writer_methods`. Keep the original
pre-W1 State and `native = full_writer.project(state)` frozen for both calls.

- `render(state, native, selection_wire, selection)` returns a
  `lineage.Request(system, data, schema, wire)`. Retain the actual outbound
  `wire` bytes. The selection arguments are the original S24e.1 request bytes
  and decoded occurrence choices. Use `None, None` if there was no occurrence
  request. Numeric abstention preserves the unanchored control content.
  Method eligibility depends on the original proof, including for unindexed
  results.
- `bind(state, native, selection_wire, selection, sent, reply)` replays that
  request and requires byte equality. Supply the W1 dict in decoded order
  after transport, finish, cap and duplicate-key checks. For example,
  `json.loads(raw, object_pairs_hook=full_writer._unique)` rejects duplicate
  keys before conversion to dict. Never sort reply keys before binding.
- On the extended request each sentence must contain exactly `uses`,
  `methods`, `text` in that order. The native U enum and sentence and uses
  limits hold. The closed C enum comes from the whole menu. Binding also
  enforces uniqueness by original passage within each sentence, including
  when different C IDs lead to the same E. Any invalid row, stale request,
  contradiction or invalid projection raises `ValueError` for the entire
  binding. Preserve the original fallback on failure.

For the inanimate fixture in `test_writer_methods.inputs()`, a decoded W1
reply can look like this.

```json
{"sentences":[
  {"uses":["U2"],"methods":["C03"],"text":"At dawn the polished blue tiles retained 92% of their gloss after cooling."},
  {"uses":["U1"],"methods":[],"text":"At dusk the red tiles lost their gloss."}
]}
```

The returned `Binding` has four attributes.

| Field | Meaning |
| --- | --- |
| `.native` | Original payload, S-to-span aliases and excluded positions. Only selected passages extend sources and aliases, once per span in selected menu order. Cards and prior S numbers stay fixed. With no selection the input triple is returned unchanged. |
| `.draft` | Native sentences with only `uses` and `text`. Preserves both U entries even for an identical pair and retains text verbatim. |
| `.rows` | Native expansion with original source order and only the sentence's selected S aliases appended in menu order. A private expansion copy collapses an identical U pair as in native 105d398. The original expansion must match the ordered union of cited cards. |
| `.audit` | Plain JSON with W1 SHA-256, status, reason, one-based sentence positions, chosen C IDs in reply order, and added S IDs in expansion order. `address_map` maps original S and selected C IDs to actual S IDs. `original_aliases` and `actual_aliases` resolve them to span IDs. |

Use the bound triple, draft and **sentence rows together** in isolated
native delivery. Expanding the unchanged cards alone cannot recover the
selected passages. Keep the genuine W1 charge even for `abstain` (every
methods array empty). `control` denotes the original two-field W1 and
`proposed` denotes unverified additions. All require actual W2, static checks,
Local and Whole under native admission. Preserve untouched answer, evidence
and history for fallback. No delivery integration runs here.

## Eligibility and limits

W1 starts from `choices.render`. The menu requires `condition_projection.offer`
and exactly the candidates recovered by
`condition_links.validate(state, native, None, None)`. No review is sent,
reused or answered. Replay checks the original ordered graph edges, proof,
report, result paths, candidate IDs, roles and passages. Mapped results,
identity and registration lines, and passages already in native cards stay
excluded. W1 sees the original data and instructions plus a fixed guide,
`method_menu` (C to U, results, role hints, record and E),
`method_passages` (E to verbatim native source) and an opaque digest of the
JSON-serializable pre-W1 state, native triple, selection and candidate paths.
Only the chosen card's own result path can support a method attachment.

An absent offer or a W1 exceeding
`len(wire) + wc.CAP["write"] + 1024 <= 32768` returns the exact control
request. There is no truncation or partial menu. A missing control request
is an error. Byte-identical control cannot fingerprint state differences
invisible to the original request. Keep each reply paired with its actual
request and snapshot. The adapter cannot authenticate caller-supplied
history, recover duplicate keys lost in decoding, or determine whether prose
really relies on the chosen method. A report ID alone cannot establish a
shared study. The byte bound cannot guarantee token fit.

## Offline QA

Run from the branch root with the requested offline environment and
`umask 077`.

```sh
python3 -B -S -m unittest research.observation_store26.test_writer_methods
```

The 17 inanimate tests cover independent choices, shared passages, stale and
contradictory addresses, duplicate U normalization, result and identity
exclusions, exact fallback and the one-byte budget boundary. Synthetic
`inputs()` request hashes at parent `8338123142ab75ec5208f8bd0538e22657de383d`
are provided for replay only. No model behavior or end-to-end quality was measured.

| Request | Bytes | SHA-256 |
| --- | ---: | --- |
| S24e.1 | 5013 | `d9051dbcf671b44e1dc497a4e0cd46ba1d06638e255a67f6987b5b1acd5a1fef` |
| S31 | 7028 | `e69060793d89569fd24d8e8a6ad5e62dcf35cddd3e0bb9bb70ffcc9dac8c6b20` |
