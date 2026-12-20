# Infrastructure addendum: unstarted admission stage only

## Context

The complete W15 upstream and all 12 first Writer requests are immutable. The first GPT service could not create its TCPStore on 32822 (`EADDRINUSE`); this is inside this host's dynamic port range. No admission was sent. Do not infer which other connection caused the conflict. This addendum preserves the failure, including its elapsed time. No disclosure of Writer text, reassessment of questions, generation, selection, prompt, decoding, model, schedule, export or evaluation change is allowed.

## Q&A & references

* **What stays fixed?** The original [transport](transport.md), 21 original execution files, external upstream lock, plan, start and first 36 request/start/response files. `scripts/writer_admission_continuation.py` pins the original service completion, failed startup and shutdown. An unknown or partial request or earlier continuation blocks dispatch. Keep the failed startup, the original Writer server and their logs in place.
* **What changes?** Only the unstarted admission service has a fresh lifetime under `admission_continuation/service/2` with ports 31162 and 31262, outside the current ephemeral range. Require no TCP peers and both IPv4 and IPv6 bind checks, then the normal owner/GPU check. The original 12 Writer events are read from disk. No physical Writer calls. Maximum 24 previously unattempted GPT local/whole calls, 36 combined and 98,304 reserved. No probes, replacements or repeats. Unavailable or rejected candidates retain the original fallback rules. An infrastructure error stops the run. GPU 2 only by explicit handoff.
* **How to verify?** In this worktree use the existing MedicalHarness virtual environment and the original offline settings. `python -B -m scripts.writer_admission_continuation check --source <full_writer> --supplement-sha <SHA of continuation.sha256>` is offline. The sole GPU operator replaces `check` with `dispatch` once. Demand both the original `writer_delivery_run replay` and addendum `replay` before using results. Report wall time including the failed startup and handoff delay separately from call times. Blind review remains unchanged.
