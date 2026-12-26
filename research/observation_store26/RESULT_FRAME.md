# S43 result frames

Use the unchanged first element of `medharness.full_writer.project(state)` for both calls.
The module performs no I/O. The bridge owns inference and supplies the decoded JSON object.

```python
from medharness import _writer_contract as wc
from research.observation_store26.result_frame import request, apply

instruction, body, schema = request(payload)
wire = wc.wire("local", instruction, body, schema)  # low, 3072 output tokens
# After decoding the reader reply as value
new_payload, audit = apply(payload, value)
has_frames = "result_frames" in new_payload
```

The reader gets the question, U-to-S paths and full visible sources once, without card text.
When `has_frames` is true, the bridge can pass `new_payload` to the unchanged Writer.
Otherwise `apply` returns the original object. Reuse W1 without resending it. Keep the
audit out of model inputs.

A synthetic reply for a path containing S3 could be

```json
{"rows":[{"u":"U1","anchor":{"s":"S3","q":"output stayed flat"},"fields":[{"role":"time","s":"S3","q":"At noon"}]}]}
```

Each of 0–8 observations has its own U, an observed outcome or effect anchor, and zero or
more distinct optional roles from the schema. U and S may recur across rows. Each quote
must occur exactly once in its named on-path `text` (1–128 Unicode code points, nonblank,
overlaps included, no normalization). Only `study` may point to a title excerpt.
Malformed structure rejects the reply. Bad paths or anchors drop the row. Bad optional
quotes and all occurrences of a repeated role are omitted independently.

Only surviving rows add `result_frames = {guide, rows}`. Each row has `u` and named
`[S, literal]` pairs including `anchor`. Locations establish neither meaning nor correct
association. Check each observation in the full excerpts. Cards and sources remain shared
and unchanged.

The audit counts input and output rows and optional fields separately, with rejection counts
by reason. Anchors count as rows. For structurally valid replies, `trace` follows input order
with zero-based indices, row rejections or kept spans and omitted roles. Each span is an
immutable `(S, start, end)` tuple (JSON array) into the original `sources[S]["text"][start:end]`.

Run from the repo root

```sh
python3 -IBS -c 'import sys, unittest; sys.path.insert(0, "."); unittest.main(module="research.observation_store26.test_result_frame")'
```
