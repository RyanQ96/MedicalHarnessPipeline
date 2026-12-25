# One optional pair at the first Writer request

This is an opt-in change to the complete Harness pipeline. The scientific
comparison remains the Writer's responsibility. The only new model input is
one `comparison_to_check` object in the first **user** message, consisting of two
existing card IDs, their result/context/identity aliases and neutral questions
about comparability, direction and separate uncertainty. No C ID, relation text,
kind, verdict, rank, extra excerpt or new evidence ID is transmitted. Sides follow
card order, even if the old comparison offered them in reverse.

The two-card syntax already permits a descriptive comparison. The missing link is
which two selected cards survived a joint check before `project` excluded the
corresponding cross-report row. Exclusion alone does not qualify any pair.

* Ordinary C/S and P1 have the same two-card capacity. Compare off/on on the
  same pre-Writer State and with the same completion setting, separately by
  upstream configuration. Hold the scope selection and all model settings fixed.
* The old `relation_witnesses` branch adds optional three-or-more-side syntax.
  The ordinary branch could ignore those options and lose individual findings.
  No witness grammar or new response variant is introduced here.
* `relation_completion` needs an already written, copied summary and supporting
  comparisons in the draft. Leave it as configured. An actual two-report draft
  position cannot trigger that special repair. An eligible write that ignores the
  navigation can still take the old branch if the old conditions hold.
* `outcome_map` operates on active cards after a shared first write. Replaying
  such a draft would skip this experiment's only intervention. Do not stack them.

## Controlled entry

On the existing complete pipeline, leave upstream flags, verifier and other
configuration as assigned. The candidate adds exactly the last flag below.
If the control has relation_completion off, keep it off on both sides.

```toml
[full_writer]
enabled = true
order = "uses_first"
revision = "preserve_explicit"
outcome_map = "off"
relation_completion = true
outcome_navigation = true
```

Incompatible combinations with witnesses, map/shared write, rebind, menu,
inline or reminder raise before transport. The ordinary enabled entry remains
`Harness.run` → `full_writer.deliver` → `export.render`. The existing explicit
`backend(tag, raw_bytes)` contract is unchanged. Never use a fabricated vote
to test a real input. There is no new route or per-pair generation call.

## No-send preflight for the input owner

Use the original State immediately before Writer, with the full ordered event
prefix, original answer, docs and spans. Do not substitute an exported final
answer or use a downstream judgment. The following has no backend and only
returns hashes to the console. It does not modify State or options.

```python
from medharness import full_writer as fw
option = dict(cfg["full_writer"], outcome_navigation=True)
check = fw.navigation_preflight(pre_writer_state, option)
print(check["audit"]["eligible"], check["audit"]["reason"],
      check["control_sha256"], check["candidate_sha256"], check["delta_bytes"])
```

The two in-memory byte strings `control` and `candidate` use the same
`_writer_contract.wire` as deliver. Compare control to the pinned W1 request
hash if one exists. The check removes only the permitted user field, serializes
back to the original wire format and requires byte equality, including key
order, schema, template and all generation parameters. The audit is the
frozen `outcome_navigation.qualify(state, payload, aliases)` result from
931da97. No single-report card means neither request exists and both hashes
are None. No qualifying pair with a nonempty projection means identical W1.
Missing actual control bytes should be recorded separately from an internal
off/on comparison.

## Delivery and failure accounting

Four existing maximums remain 2,048 write, 2,048 complete, 3,072 Local and
3,072 Whole (10,240 completion tokens per path). Require actual input plus
reserved tokens within 32,768 at each request. Preflight measures bytes only.
It is not a token check. Keep the existing external pre-send resource guard.
Subsequent bytes depend on the actual draft. They match off/on only when the
respective preceding responses also match. Do not transfer votes.

Active exposures add the qualification audit under the final `full_writer`
event's `outcome_navigation`. `paired_draft_positions` and
`paired_kept_positions` are one-based original draft positions using both U
IDs. They cannot establish that a relationship is expressed or valid. The
actual bindings remain in `first_draft`, `candidate`, `final_indices`,
`admitted`, and the physical State. Article-level deduplication in render
cannot support another sentence.

Untriggered execution preserves all original behavior, including its fallback.
On active failure the original event records the failure reason and
`fallback=true`. The additional `blocked_upstream_fallback=true` records
that the unadmitted upstream answer was retained for audit only. The exported
answer is empty, a counted failure. A rejected sentence may still leave a
nonempty residual, but only after the original Whole approves that exact
residual. Do not count suppression of an old fallback as a quality improvement.

## Reproduce the CPU check

From this worktree with the existing Python environment, run

```bash
PYTHON="$HOME/MedicalHarness/.venv/bin/python" bash docs/outcome_writer/check.sh
```

The script loads only the pinned parent Writer source and the new synthetic
depot tests, blocks sockets and subprocesses inside Python, and compares the
old/new request streams, states apart from timing, and active failure behavior.
For the two-depot synthetic case W1 grows by 503 bytes. No exposure adds zero.
The script prints all four corresponding SHA-256 values. These are fixture
hashes only.

The synthetic endpoint mismatch reaches the navigation gate if upstream
joint support was wrongly asserted. Two downstream false approvals can still
release unwarranted equivalence or causality. Identity is a typed, literal
map anchor, not a guarantee of independence, uniqueness outside that map,
or correct interpretation by the mapper. A result role can itself be wrong.
These are failure cases for independent evaluation. Count supported
comparisons only when each side supplies the correct endpoint, analysis,
arms, conditions and uncertainty. Protect atomic results and contrary
findings. See PLAN.md for stopping criteria.
