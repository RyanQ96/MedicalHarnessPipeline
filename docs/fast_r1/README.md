# Fast R1 | CPU handoff

Frozen V3 parent 523c21f99fefdff1cc092b1761efbad7b5191bb3. The design was committed first at c673598. The four-field contract is off unless explicitly enabled in Fast V3.

Run the isolated checks from the worktree root with `bash docs/fast_r1/check.sh`. The script uses the local Python environment or an explicit PY override. It first loads the pinned parent Fast module directly from Git, checks the synthetic control hashes, then runs only the new fictional inventory tests in fresh interpreters and reproduces inventory_bytes.json. It neither instantiates a retriever nor opens an inference endpoint. The fixture injects invented stock records at Harness.retrieve and in-memory replies at fast_backend. Planning wires, window packing, schemas, validation, routing, both checks and export use the actual program.

## Integration

Use the normal Harness.run interface with configs/fast_r1.toml, which inherits configs/fast_v3.toml and sets fast.reader_compact to true. Model roles and client settings are inherited. No new call type or response envelope is required. No deployed configuration changed. Reject incompatible modes before planning.

The first possible divergence is read. Its system message changes only to express the observation contract and comparison semantics. Its user payload stays byte-identical. The observations item schema, including the one used on supplement, requires exactly these keys in declaration order.

| Key | Contract |
| --- | --- |
| facet | One allowed facet |
| result | One to three displayed addresses from a single report |
| context | Zero to three displayed addresses from that report. Context can qualify a result |
| text | A nonblank, stand-alone factual sentence linking the outcome and any stated population to the relevant arms, estimates, time, units and uncertainty |

The unchanged output validator rejects malformed membership, extra labels and unknown addresses. Blank text and invalid paths are dropped at binding. A reordered valid object is projected into schema order for the Writer after validation. The original Reader event remains intact. Each Writer card is id followed by the four fields above. There are no substitute labels. The WRITE instruction, source objects, alternative construction, static rules, Local, Whole and export code remain unchanged. The primary reader still allows eight observations and the supplemental reader two. Search remains exclusive to the primary reader. Its pre-normalization challenge population still excludes otherwise invalid overlapping paths.

Any later call can change when the generated observations change, including the need for supplemental reading. Always use the actual new sequence, U IDs, sources and fresh judgments in a separately authorized run. No reuse of prior responses after divergence. Consumers expecting outcome or comparison in fast_read, fast_supplement or fast_summary.cards must accept the named four-field observations. External dispatchers, receivers, scoring and constrained-decoder performance were outside this test.

## Serialization check

Only synthetic ordinary JSON measured in UTF-8 bytes. Both versions deliver three sentences on the normal fixture and four on the conflict fixture. Both judgments and each final render are byte-identical under these fixed incoming facts, drafts and decisions. The mock completion accounting deliberately charges every stage its entire cap.

| Scenario | Requests | All request bytes V3 → R1 | Message content bytes V3 → R1 | All fabricated reply value bytes V3 → R1 |
| --- | ---: | ---: | ---: | ---: |
| Ordinary | 6 | 16207 → 15907 | 11310 → 11116 | 1170 → 978 |
| One conflict supplement | 7 | 19928 → 19472 | 13820 → 13560 | 1639 → 1383 |

Each Reader request shrinks by 84 bytes in these fixtures, including two fewer system content bytes. The Writer request shrinks by 216 or 288 bytes. IDs, facets, addresses, source lines, counterevidence, Writer sentences and their links remain fixed. No savings were measured in tokens, throughput or latency. Longer self-contained prose or a different number of cards can offset any savings.

The maxima for plan, screen, read, write, local and whole remain 288, 224, 1088, 832, 320 and 192. This allows 2944 completion tokens across six calls. A single optional 640-token supplement permits 3584 across seven. The original 32768 context check and template allowance are unchanged. The tests exercise transport and vote loss, static failure, rejection, alternative routing, unsafe residuals and partial removal. Early termination is still charged and does not establish success.

## Limits

* The same address can retain different findings or facets. Equal four-field objects collapse even if their old labels differed. In the collision fixture the following U3 becomes U2. This can remove distinctions the new text failed to express.
* One report and valid addresses do not prove role assignment. Deliberately swapping the arm values or putting an effect line in context can still produce a false export if both checks accept it. The tests exercise those errors and their rejection paths. Numeric presence alone cannot resolve them.
* There is no evidence here of better or faster actual answers. A future comparison must retain the same supported facts and conflicts, check missed sides, misbindings, failures and empties, and count end-to-end time at matched hardware and workload. No inference or evaluation permission accompanies this package.
