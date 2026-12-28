# T5.2 — paragraph Writer (opt-in)

Use the [T5.1 configuration and first-read boundary](T51-result-focus.md) unchanged, adding only `paragraph_writer=True`. This requires `result_focus=True` and its prerequisites; it enables nothing implicitly. Omission or `False` selects the original Writer. `Pipeline.run_from_map(frozen)` still **requests the map first**. The caller, not this change, handles any replay of identical requests. No cache, driver, extra stage or budget change.

**What changes.** Only the `write` system message, response schema and decoding change. The question, facets, displayed plan and linked source lines are identical. E labels are references, not output slots. Write one paragraph in reading order as a variable-length `sentences` array. Each item chooses `cards` (exact mapped finding IDs), `endpoint` and `synthesis` before `text`. The Writer may combine arm-specific groups into one concrete result (`false`) or compare reports in a single qualitative conclusion (`true`), even without a map comparison slot. It should distinguish agreement in direction from magnitude and strength, preserving analysis scope, protocol and comparator orientation. Verbatim source lines outrank the reader and map.

**Binding.** A normal E label must contain every selected ID and resolves to its original endpoint name. `cross` requires mapped IDs that no one group covers. A joint endpoint is keyed by the exact sorted support set, without changing citation order or claiming membership in any individual group. Thus the existing relation editor cannot borrow the joint row's citations for a single study. It may also miss a useful edit across different support sets. The raw reply is retained; malformed bindings are discarded whole, not partially salvaged. Embedded line breaks are folded before checking. The normal verification, repair/recheck, relation and scope gates and exporter consume the same sentence metadata as before. No valid sentence means no unchecked fallback.

**CPU evidence.** `tests/test_spark2_paragraph_writer.py` uses synthetic network reports only. It compares serialized chat messages and kwargs (including schema order) for omitted vs disabled and for every non-Writer call on matched drafts, including repair/recheck and both whole-review vetoes. It also exercises first-map replay, three-group comparison, reordered support, split arms in one report, invalid bindings and actual citation export.

```sh
PYTHONPATH=/home/qiurui96/MedHarnessRecovery/isolated-verify31-python CUDA_VISIBLE_DEVICES='' python3 -BS -m unittest discover -s tests -p 'test_spark2*.py'
```

These tests establish request isolation and structural handling, not model quality or runtime. Valid links do not prove entailment, correct summary tagging or non-repetition. Changed prose, citation sets or sentence counts can change downstream inputs and conditional call counts; only identical inputs are expected to replay byte-for-byte.
