# P5 | Private scoring handoff

Use the competition/hybrid-selection worktree as the current directory. This is an offline administrative workflow. Keep each reader in an isolated workspace. Give each reader only their assigned instructions.md and item-NN.txt files from the current phase, and ask for one JSON line per item. Ask for content_group on each answer or explicit null when undecidable. Quoted strings use JSON escaping to distinguish embedded line breaks from separate sentences. Use the answer IDs verbatim and local one-based integer sentence numbers for groups. Allow ties and abstention.

The packet producer records the raw byte SHA-256 of each sealed key in reader order before phase one. Send only the hashes to the packet administrator. Keep the original digests and packet hashes in an independent, dated manifest. The keys remain sealed until both pairs of ballots are ready. Each key contains one object per question with question_sha256 over the exact UTF-8 question and arms mapping the prespecified labels to that reader's opaque answer IDs. Distinct labels can share an answer ID. The two packets must use disjoint item and answer IDs. Both packets must contain all questions in the pinned panel and the same unique answers per question.

The commands below use absolute variables for two packet paths, their committed key digests, a fresh private output directory, then the two first and second ballots and finally the two sealed key paths. Supply every pair in reader order.

```bash
umask 077
py=/home/qiurui96/MedicalHarness/.venv/bin/python
export PYTHONPATH="$PWD" PYTHONDONTWRITEBYTECODE=1
common=(--packets "$R1" "$R2" --root "$PRIVATE")
"$py" -m scripts.p5_blind phase1 "${common[@]}" --key-sha256 "$H1" "$H2"
"$py" -m scripts.p5_blind phase2 "${common[@]}" --first "$F1" "$F2"
"$py" -m scripts.p5_blind score "${common[@]}" --first "$F1" "$F2" --second "$T1" "$T2" --keys "$K1" "$K2"
```

Run each command again with --check to verify its exact output. The default S inventory is historical, A, B, B+, C and D, plus each with the _post suffix. For M add --panel M on all three commands and --arms followed by the exact prespecified inventory on phase1 only. Keep M separate.

* Phase one creates phase1/r1 and phase1/r2. No targets or crosswalks are read.
* Phase two rechecks the first presentation, validates both complete first ballots, freezes their byte digests, then loads the pinned retired targets. It creates phase2/r1 and phase2/r2 with distinct randomized masks. Keep order.private.json, lock files and all other sides out of reader workspaces. No phase-one edits.
* Score verifies both stages and seals the second ballots before consulting the committed keys. Wrong answers, wrong questions, missing arms, duplicate JSON keys, nonminimal supersets, ID collisions, altered excerpts and stale mappings stop the join. A lock enforces byte identity on replay. External manifest verification remains necessary if the operator can replace the whole directory.
* The private metrics.json contains all label combinations in lexical order. Every difference and win is **left relative to right**. Read grounded alongside credited, shared and strict. The support screen requires full support from both readers. A zero change in count can still exchange which facts survived. Distinguish ties, split votes, abstentions and identical outputs. The style analysis is restricted to mutually equivalent answers with matched grounded targets and clean support and relations.

No model routing, serving, inference, reading of live packets or blind review is performed by the validation tests.
