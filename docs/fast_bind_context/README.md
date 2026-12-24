# Bind Context offline acceptance

Based on 0ea9362, design 629ce61. Opt in via configs/fast_bind_context.toml. No engine or run package. Only the synthetic warehouse tests in this sparse tree are needed.

```sh
sha256sum -c docs/fast_bind_context/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p 'test_fast*.py'
```

## What is visible

The old Local call has cases and sources only. Whole already has the question. After the existing static and pair checks, the new flag activates only if a relation remains among actual Local cases. The same packet is built in reverse order first to preserve the old source dictionary. Only its private list of cases is then reversed into draft order. The unmodified question is one JSON string and relation_ids names only surviving relations. Earlier result D IDs are visible in order, including gaps. No new claim text, invented antecedent, guessed match, label, source or vote is added.

The original Local instruction remains intact with an extra 542 UTF-8 bytes. Only relations may use the question and earlier results to resolve a unique referent within scope. They must still establish each side with their own links. The mapping from W to D and Whole's obligation to check the actual surviving combination stay unchanged. If the flag is absent, false, or no relation survives, the entire Local wire is unchanged, including presentation order. With a surviving relation, only Local differs for matched mock decisions. This is one presentation treatment. It cannot separately attribute a later effect to ordering, role metadata, the question or the instruction.

| Synthetic inventory | Parent message bytes | Enabled message bytes | Parent POST body bytes | Enabled POST body bytes |
|---|---:|---:|---:|---:|
| Two results only | 1932 | 1932 | 2566 | 2566 |
| Two results and one relation | 2178 | 2811 | 2914 | 3561 |
| Ten rows including two relations | 3436 | 4075 | 4792 | 5447 |

The original byte guard permits at most 30400 Local message bytes with 2048 reserved for formatting and a 320-token completion. Tested the last permitted byte and the first rejected byte. The latter makes zero backend calls. Reported prompt + 320 above 32768 or completion over 320 stops without retry. A larger input can now cause a context stop. No trimming or alternate request is attempted. The byte check does not measure real tokenization or service speed.

## What remains uncertain

The mock responses exercise plumbing. The question cannot insert a new JSON key or system message through quotes, but a model could still follow malicious text inside the data. All cases share one context. An uncertainty line linked only by D1 is visible in the source dictionary yet absent from D3's links. An injected D3 rejection retains both valid details. Two injected false approvals still deliver the unsupported qualifier. The same failure is reachable for ambiguous references, reversed arms on a shared line, equal effects in incompatible units and unwarranted significance. One surviving Local item with an unsafe Whole remainder produces an empty answer. There is no semantic enforcement by the serializer and no evidence of better judgment from these tests.
