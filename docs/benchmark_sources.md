# Gold source provenance only

From this worktree (gold base `ced3a33dd861ec924f530067981a51ee8e7f9906`):

```sh
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
R=/home/qiurui96/MedicalHarness B=/home/qiurui96/MedicalHarnessReports
PYTHONPATH=. "$R/.venv/bin/python" -B tests/test_benchmark_sources.py
"$R/.venv/bin/python" -B scripts/benchmark_sources.py --index "$R/data/index" \
  --ef2-gold "$B/wt-evidence-first-97478af1/docs/results/ef2/gold.jsonl"
sha256sum data/benchmark_sources/{audit.json,exceptions.tsv}
```

Ignored `audit.json` contains source/target records, zero-based half-open character offsets, exact reconstructions and all group failures. `exceptions.tsv` indexes errors and notes by qid/target. Nonzero exit for failed checks or any incomplete full alternative. SHA-256: audit `0e33ce9f222ee9f32d1fe472147916d4d41bc69ca26f841cb9ed703e8f8844f2`; TSV `322ae0633eb9f99aec23fe88711985d9fe3340fb50dd66a4d744d21293f18640`; external EF2 gold `c5b8dfe305bef845067fc7ad2866ab26780a4f7c1831b02b9de7910cbe528d1e`.

- Dev: 20 qids, 28 scopes and 91 nuggets verified as raw substrings (no sentence IDs or hashes). W8/9/10/11/12/14/16/17: 114 qids, 263 scopes, 456 nuggets, 122 identifiers exact at IDs; 263 hashes match. Keep original separators: joining with spaces changes 62 exact quotes.
- Demo W6: 27 full targets, 32/32 alternative groups resolved (81 ID occurrences); 3 partial and 10 unknown unscored. `/` separates alternatives; every ID within one group is required. Reference PMIDs are checked separately from trace evidence. PMT2_5 reference 35544666 is declared absent.
- Diagnostic only: W19/W19B/EF2 have 2/9/9 scopes reconstructible only as space-joined sentences (11 noncontiguous, 9 whitespace-only). All 48 nuggets, 36 identifiers and 36 hashes match. Joined scopes are **not** contiguous quotes.

No unexpected missing evidence. Resolution checks addressability, not semantic truth, completeness or eligibility.
