# Offline handoff

The source pin is 3bd2b4dfcfd550ad3098c012281e201df4f8594c. Its child adds only checks and documentation. Reproduce from the worktree root without a server.

~~~sh
sha256sum --check docs/full_quality/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p test_full_quality.py -v
~~~

Use cli.load_config("configs/full_quality_1224.toml"), Harness.run(qid, question) and the existing CLI render. Omit shared_write. The configuration inherits existing index and endpoint settings. Record any environment path or port overlays separately. Before any such overlay the merged UTF-8 JSON (sort_keys=True, ensure_ascii=False, separators=(",", ":")) has SHA256 aa4c4b6c76ddc14c9df1ca3e52d34cab401d7d3dd7cfc3239b824057ee9e3a6d. Remove only full_writer.comparison_fidelity for the comparison. Unmodified w15_recheck alone lacks these late Writer and scope settings.

The synthetic fixture starts at the prepared pre-reconsider state, takes the ordinary STOP action and exercises Harness.run through Writer admission and export.render. The upstream, model, hardware and quality have not been tested here. Independent comparison with both original Writer modules at 6b5c4c1 matched all control requests, rendered rows and Writer summaries except time across ten scripted paths. The two existing offer paths (keep and bind) also matched throughout with the new switch. For ordinary completion, only the second request's system content differed given identical replies. The new system adds 696 characters or 698 serialized wire bytes. Token count needs the actual tokenizer. The original caps remain 2048 + 2048 + 3072 + 3072, at most 10240 reserved completion tokens for the Writer alone. Check the original 32768 context limit with each reserve included.

Use the full_writer event and individual request hashes. comparison_fidelity=true in the event records entry into the new ordinary completion branch, including failed attempts. A binding offer remains on the unmodified relation_completion branch. Actual text changes require fresh Local and Whole checks whenever admissible. Partial delivery may have fallback=false. Compare candidate with final_indices, admitted and exported spans. An empty or failed admission restores the pre-Writer answer and sets fallback=true. A successful export of that answer is not evidence of a successful revision. Never impute an earlier Writer response or credit a retained pre-Writer claim to this intervention.

The examples include two increases with different statistical uncertainty. Even without a new numerical claim, asserting that the warehouse drove the difference can pass when both scripted votes are wrong. Likewise the admission contract can discard both supported and unsupported observations in one sentence. These are open risks.
